#!/usr/bin/env python3
import argparse
import codecs
import fcntl
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
from itertools import groupby
from pathlib import Path, PurePosixPath
from threading import Event

from mpd import MPDClient, MPDError


ROOT = Path('/data/modal')
STATE = ROOT / '.fetch-data'
LOCK = STATE / 'lock'
PLAYLIST = ROOT / 'playlist.m3u'
SCHEDULE = STATE / 'schedule.json'
PENDING_PLAYLIST = STATE / 'pending.m3u'
RELOADING_PLAYLIST = STATE / 'reloading.m3u'
CACHE = ROOT / 'cache'
CACHE_MANIFEST = CACHE / '.batch.json'
ACTIVE = Path('/data/mpd/music')
LIMIT = 1_000_000_000
MAX_TRACKS = 16_383  # MPD defaults to 16,384, including the end marker.
QUEUE_CHUNK = 128
RETRY_DELAY = 15
RECOVERABLE = (OSError, subprocess.SubprocessError, MPDError, ValueError, RuntimeError)


class PrefetchCancelled(Exception):
    pass


def modal_volume(command, *args, prefetch=None):
    options = ('--json',) if command == 'ls' else ()
    argv = ('modal', 'volume', command, *options, 'tor', *args)
    timeout = 60 if command == 'ls' or args[0] == '/playlist.m3u' else 900
    deadline = time.monotonic() + timeout
    with subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, start_new_session=True) as process:
        try:
            while True:
                if prefetch is not None and (prefetch.is_set() or PENDING_PLAYLIST.exists()):
                    raise PrefetchCancelled
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                try:
                    output, _ = process.communicate(timeout=min(remaining, 1) if prefetch else remaining)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, argv)
        return output


def save_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value), encoding='utf-8')
    temporary.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def volume_path(value):
    path = PurePosixPath(value.lstrip('/'))
    if not path.parts or '..' in path.parts or any(ord(char) < 32 for char in value):
        raise ValueError(f'Invalid Modal volume path {value!r}')
    return path


def read_playlist(playlist):
    tracks = {}
    size = None
    for number, line in enumerate(playlist.read_text(encoding='utf-8-sig').splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith('#EXTBYT:'):
            value = stripped.partition(':')[2].strip()
            if not value.isascii() or not value.isdecimal():
                raise ValueError(f'Invalid #EXTBYT size in playlist.m3u at line {number}')
            size = int(value)
        elif stripped and not stripped.startswith('#'):
            if '://' in line:
                raise ValueError(f'Expected a path on Modal volume tor, got {line!r}')
            path = volume_path(line)
            if size is not None or path not in tracks:
                tracks[path] = size
            size = None
    if not tracks:
        raise ValueError('playlist.m3u contains no track paths')
    return tracks


def shuffle_tracks(tracks):
    groups = {}
    for path in tracks:
        groups.setdefault(path.parent, []).append(str(path))
    folders = list(groups.values())
    random.shuffle(folders)
    return [track for folder in folders for track in folder]


def tagged_sizes(tracks):
    return {str(path): size for path, size in tracks.items() if size is not None}


def load_schedule():
    if SCHEDULE.exists():
        return read_json(SCHEDULE)

    playlist = STATE / 'playlist.download'
    playlist.unlink(missing_ok=True)
    modal_volume('get', '/playlist.m3u', str(playlist))
    tracks = read_playlist(playlist)
    schedule = {'tracks': shuffle_tracks(tracks), 'cursor': 0, 'sizes': tagged_sizes(tracks)}
    playlist.replace(PLAYLIST)
    save_json(SCHEDULE, schedule)
    return schedule


def request_refresh():
    with tempfile.TemporaryDirectory(dir=STATE) as temp:
        playlist = Path(temp) / 'playlist.m3u'
        modal_volume('get', '/playlist.m3u', str(playlist))
        read_playlist(playlist)
        playlist.replace(PENDING_PLAYLIST)
    print('Playlist fetched. The next batch will use the new playlist.')


def remote(path):
    return '/' if str(path) == '.' else f'/{path}'


@lru_cache(maxsize=32)
def list_folder(folder, prefetch):
    rows = json.loads(modal_volume('ls', remote(folder), prefetch=prefetch))
    entries = {}
    for row in rows:
        path = volume_path(codecs.decode(row['filename'], 'unicode_escape'))
        if len(path.parts) == 1 and folder != PurePosixPath('.'):
            path = folder / path
        entries[path] = row['size'] if row['type'] == 'file' else None
    return entries


def plan_batch(order, sizes, cursor, prefetch):
    size = 0
    batch = []
    downloads = {}
    whole_folders = set()
    position = cursor % len(order)
    while position < len(order):
        folder = PurePosixPath(order[position]).parent
        end = position + 1
        while end < len(order) and PurePosixPath(order[end]).parent == folder:
            end += 1

        paths = [PurePosixPath(track) for track in order[position:end]]
        tracks = {path: sizes.get(str(path)) for path in paths}
        if any(length is None for length in tracks.values()):
            entries = list_folder(folder, prefetch)
            tracks = {path: entries.get(path) if length is None else length for path, length in tracks.items()}
        available = {path: length for path, length in tracks.items() if isinstance(length, int) and length >= 0}

        # Include artwork and other files when the complete leaf folder fits.
        files = available
        track_total = sum(available.values())
        starts_folder = position == 0 or PurePosixPath(order[position - 1]).parent != folder
        if (available and len(batch) + len(paths) <= MAX_TRACKS and size + track_total <= LIMIT
                and starts_folder and folder != PurePosixPath('.')):
            entries = list_folder(folder, prefetch)
            if all(isinstance(length, int) and length >= 0 for length in entries.values()):
                whole_folder = entries | available
                if sum(whole_folder.values()) <= LIMIT:
                    files = whole_folder
                    if files == entries:
                        whole_folders.add(folder)
        total = sum(files.values())

        if total <= LIMIT and len(paths) <= MAX_TRACKS:
            if batch and (size + total > LIMIT or len(batch) + len(paths) > MAX_TRACKS):
                break
            batch.extend(paths)
            downloads.update(files)
            size += total
            position = end
            continue

        # Keep a large folder in order across batches. A file is indivisible.
        for path in paths:
            length = available.get(path, 0)
            if len(batch) >= MAX_TRACKS or (batch and size + length > LIMIT):
                break
            batch.append(path)
            if path in available:
                downloads[path] = length
            size += length
        break

    return batch, downloads, whole_folders


def empty_directory(directory, *, keep=None):
    if directory.resolve() != directory:
        raise RuntimeError(f'Refusing to clear a symlinked directory: {directory}')
    directory.mkdir(parents=True, exist_ok=True)
    for entry in list(directory.iterdir()):
        if entry == keep:
            continue
        if not entry.is_symlink() and entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def apply_refresh():
    if not RELOADING_PLAYLIST.exists():
        try:
            PENDING_PLAYLIST.replace(RELOADING_PLAYLIST)
        except FileNotFoundError:
            return None

    tracks = read_playlist(RELOADING_PLAYLIST)
    empty_directory(CACHE)

    schedule = {'tracks': shuffle_tracks(tracks), 'cursor': 0, 'sizes': tagged_sizes(tracks)}
    save_json(SCHEDULE, schedule)
    RELOADING_PLAYLIST.replace(PLAYLIST)
    list_folder.cache_clear()
    print('Using refreshed playlist.m3u', flush=True)
    return schedule


def prepare_batch(order, sizes, cursor, prefetch=None):
    if CACHE_MANIFEST.exists():
        batch = read_json(CACHE_MANIFEST)
        if batch['start'] != cursor:
            raise RuntimeError(f'Unexpected batch at {CACHE}')
        return

    tracks, downloads, whole_folders = plan_batch(order, sizes, cursor, prefetch)
    print(f'Downloading {len(tracks)} tracks ({sum(downloads.values()):,} bytes) to {CACHE}', flush=True)
    empty_directory(CACHE)
    verified = set()
    for folder, entries in groupby(downloads.items(), key=lambda item: item[0].parent):
        files = dict(entries)
        if folder in whole_folders:
            destination = CACHE / folder.parent
            destination.mkdir(parents=True, exist_ok=True)
            modal_volume('get', remote(folder), str(destination), prefetch=prefetch)
        else:
            for path in files:
                destination = CACHE / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                try:
                    modal_volume('get', remote(path), str(destination), prefetch=prefetch)
                except subprocess.CalledProcessError:
                    list_folder.cache_clear()
                    if list_folder(folder, prefetch).get(path) is not None:
                        raise
                    destination.unlink(missing_ok=True)
        for path, size in files.items():
            downloaded = CACHE / path
            if not downloaded.is_file():
                print(f'Skipping {path}: file was not downloaded', file=sys.stderr, flush=True)
                continue
            if downloaded.stat().st_size != size:
                print(f'Skipping {path}: expected {size:,} bytes', file=sys.stderr, flush=True)
                downloaded.unlink()
                continue
            verified.add(path)

    for path in tracks:
        if path not in downloads:
            print(f'Skipping {path}: no file size found on Modal', file=sys.stderr, flush=True)

    save_json(CACHE_MANIFEST, {
        'start': cursor,
        'end': cursor + len(tracks),
        'tracks': [str(path) for path in tracks if path in verified],
    })


def activate_batch():
    batch = read_json(CACHE_MANIFEST)
    for entry in list(CACHE.iterdir()):
        if entry != CACHE_MANIFEST:
            entry.rename(ACTIVE / entry.name)
    CACHE_MANIFEST.unlink()
    return batch


@contextmanager
def mpd_session():
    client = MPDClient()
    client.timeout = 10
    client.connect('127.0.0.1', 6600)
    try:
        yield client
    finally:
        client.disconnect()


def wait_for_mpd():
    deadline = time.monotonic() + 30
    while True:
        try:
            with mpd_session() as client:
                client.ping()
            return
        except (OSError, MPDError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def is_playing(status):
    return status['state'] in ('play', 'pause')


def write_end_marker():
    with tempfile.NamedTemporaryFile(prefix='modal-batch-end-', suffix='.wav', dir=ACTIVE, delete=False) as file:
        # The marker gives MPD an observable end-of-batch track.
        with wave.open(file, 'wb') as audio:
            audio.setparams((2, 2, 48_000, 0, 'NONE', 'not compressed'))
            audio.writeframes(bytes(4 * 48_000 * 4))
        marker = Path(file.name)
    marker.chmod(0o644)
    return marker.name


def start_batch(client, batch):
    tracks = batch['tracks']
    if not tracks:
        return []

    while is_playing(client.status()):
        time.sleep(2)
    marker = write_end_marker()
    client.rescan()
    while client.status().get('updating_db'):
        time.sleep(0.25)
    indexed = {entry['file'] for entry in client.listall() if 'file' in entry}
    if marker not in indexed:
        raise RuntimeError('MPD did not index the batch-end marker')
    for track in tracks:
        if track not in indexed:
            print(f'Skipping {track}: MPD did not index it', file=sys.stderr, flush=True)
    tracks = [track for track in tracks if track in indexed]
    if not tracks:
        return []
    tracks.append(marker)

    client.command_list_ok_begin()
    client.clear()
    client.clearerror()
    client.random(0)
    client.repeat(0)
    client.single(0)
    client.consume(1)
    client.command_list_end()

    song_ids = []
    for offset in range(0, len(tracks), QUEUE_CHUNK):
        client.command_list_ok_begin()
        for track in tracks[offset:offset + QUEUE_CHUNK]:
            client.addid(track)
        song_ids.extend(client.command_list_end())
    client.play(0)
    return song_ids


def watch_batch(client, song_ids):
    previous_version = None
    marker_seen = False
    while True:
        status = client.status()
        if error := status.get('error'):
            raise RuntimeError(f'MPD reported {error}')
        if status['state'] == 'play' and status.get('songid') == song_ids[-1] and status['playlistlength'] == '1':
            marker_seen = True
        if status['playlist'] != previous_version:
            pending = [song['id'] for song in client.playlistinfo()]
            if pending and pending != song_ids[-len(pending):]:
                raise RuntimeError('MPD queue changed while this batch was active')
            previous_version = status['playlist']
        if status['state'] == 'stop' and status['playlistlength'] == '0':
            if marker_seen:
                return
            raise RuntimeError('MPD queue emptied before the batch-end marker played')
        yield
        time.sleep(0.5)


def play_batches():
    wait_for_mpd()
    with mpd_session() as client:
        client.stop()
        client.clear()
    empty_directory(ACTIVE)
    empty_directory(CACHE)
    schedule = apply_refresh() or load_schedule()
    skipped = 0
    cancel_prefetch = Event()

    with ThreadPoolExecutor(max_workers=1) as downloader:
        try:
            while True:
                if refreshed := apply_refresh():
                    schedule = refreshed
                    skipped = 0
                try:
                    prepare_batch(schedule['tracks'], schedule['sizes'], schedule['cursor'], cancel_prefetch)
                except PrefetchCancelled:
                    continue
                if PENDING_PLAYLIST.exists():
                    continue
                batch = activate_batch()
                playing_schedule = schedule
                next_batch = None
                with mpd_session() as client:
                    song_ids = start_batch(client, batch)
                    if song_ids:
                        count = len(song_ids) - 1
                        print(f'Playing batch of {count} tracks', flush=True)
                        next_batch = downloader.submit(
                            prepare_batch, schedule['tracks'], schedule['sizes'], batch['end'], cancel_prefetch
                        )
                        for _ in watch_batch(client, song_ids):
                            if (next_batch is None or not next_batch.done()
                                    or not PENDING_PLAYLIST.exists()):
                                continue
                            # The previous download has released the shared cache.
                            next_batch = None
                            try:
                                refreshed = apply_refresh()
                            except RECOVERABLE as error:
                                print(f'fetch_data.py: {error}. Will retry refresh after playback.',
                                      file=sys.stderr, flush=True)
                                continue
                            if refreshed is None:
                                continue
                            schedule = refreshed
                            next_batch = downloader.submit(
                                prepare_batch, schedule['tracks'], schedule['sizes'], schedule['cursor'],
                                cancel_prefetch,
                            )
                        print(f'Finished batch of {count} tracks', flush=True)
                        skipped = 0
                    else:
                        skipped += batch['end'] - batch['start']
                if schedule is playing_schedule and not RELOADING_PLAYLIST.exists():
                    schedule['cursor'] = batch['end']
                    save_json(SCHEDULE, schedule)
                empty_directory(ACTIVE)
                if skipped >= len(schedule['tracks']):
                    raise RuntimeError('No playable tracks found in a full pass through the playlist')
                if next_batch is not None:
                    try:
                        next_batch.result()
                    except PrefetchCancelled:
                        continue
                    except RECOVERABLE:
                        if not PENDING_PLAYLIST.exists():
                            raise
        finally:
            cancel_prefetch.set()


def stop_fetcher(signum, _frame):
    sys.exit(128 + signum)


def main():
    parser = argparse.ArgumentParser(description='Play batches of music from Modal volume tor.')
    parser.add_argument('--refresh', action='store_true', help='Fetch a new playlist for the next batch')
    options = parser.parse_args()

    STATE.mkdir(parents=True, exist_ok=True)
    if options.refresh:
        request_refresh()
        return
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another fetch_data.py process is running') from None
        reset_pending = True
        while True:
            try:
                if reset_pending:
                    # Keep the lock file so every fetcher locks the same inode.
                    empty_directory(STATE, keep=LOCK)
                    PLAYLIST.unlink(missing_ok=True)
                    reset_pending = False
                play_batches()
            except RECOVERABLE as error:
                print(f'fetch_data.py: {error}. Retrying playback.', file=sys.stderr, flush=True)
                list_folder.cache_clear()
                for _ in range(RETRY_DELAY):
                    time.sleep(1)
                    if PENDING_PLAYLIST.exists():
                        break


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, stop_fetcher)
    try:
        main()
    except RECOVERABLE as error:
        sys.exit(f'fetch_data.py: {error}')
