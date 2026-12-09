"""Serve Ogg Opus over HTTP from lossless audio on a Modal Volume."""

import argparse
import asyncio
import codecs
from collections import deque
import logging
import os
import posixpath
import random
import queue
import resource
import threading
import time
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from fractions import Fraction
from itertools import chain
from pathlib import Path

import anyio
import av
import modal
import uvicorn
from fastapi import FastAPI, HTTPException
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.staticfiles import StaticFiles

LOG = logging.getLogger("uvicorn.error")
MAX_CHUNK = 64 * 1024
MAX_PENDING_PAGES = 4
OPUS_RATE = 48_000
STREAM_BUFFER_SECONDS = 5
MAX_SHARED_BYTES = 512 * 1024
MAX_SHARED_PAGES = 128
MAX_HEADER_BYTES = 256 * 1024
PLAYER_DIR = Path(__file__).resolve().with_name("player") / "dist"
EXCLUDED_SUFFIXES = {".m4a", ".m4b", ".mka", ".mkv", ".mks", ".mk3d", ".webm"}
PLAYLIST_SUFFIXES = {".m3u", ".m3u8", ".pls", ".cue"}


@dataclass(frozen=True)
class Settings:
    bitrate: int = 256_000
    complexity: int = 10
    chunk_size: int = MAX_CHUNK
    max_streams: int = 2
    metrics: bool = False
    max_clients: int = 16
    clock_sync: bool = True


class StreamError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


class VolumeReader:
    """Let the producer pull SDK blocks on demand, including from PyAV's read callback."""

    def __init__(self, transcode, runner):
        self.transcode = transcode
        self.runner = runner
        self.chunks = transcode.volume.read_file.aio(transcode.path)
        self.remaining = memoryview(b"")
        self.error = None

    async def next_chunk(self):
        stream = self.transcode
        with stream.lock:
            if stream.stopped.is_set():
                return None
            stream.reader = (asyncio.get_running_loop(), asyncio.current_task())
        try:
            async with asyncio.timeout(90):
                data = await anext(self.chunks, None)
            if data is not None:
                stream.downloaded += len(data)
            return data
        finally:
            with stream.lock:
                stream.reader = None

    def read_block(self):
        return self.runner.run(self.next_chunk())

    def read(self, size):
        if size == 0 or self.transcode.stopped.is_set():
            return b""
        while not self.remaining:
            try:
                data = self.read_block()
            except Exception as exc:
                self.error = exc
                raise
            if data is None:
                return b""
            self.remaining = memoryview(data)
        limit = self.transcode.settings.chunk_size
        size = min(size, limit) if size > 0 else limit
        data = bytes(self.remaining[:size])
        self.remaining = (
            self.remaining[size:] if size < len(self.remaining) else memoryview(b"")
        )
        return data

    def close(self):
        self.runner.run(self.chunks.aclose())


def audio_filters(frame, layout, *, regenerate_pts=False):
    graph = av.filter.Graph()
    graph.threads = 1
    filters = [
        graph.add_abuffer(
            sample_rate=frame.sample_rate,
            format=frame.format.name,
            layout=frame.layout.name,
            time_base=frame.time_base or Fraction(1, frame.sample_rate),
        ),
        graph.add("aresample", "48000:resampler=soxr:precision=22"),
        graph.add("dynaudnorm", "f=500:g=31:p=0.95:m=8:r=0.22:s=25.0"),
        graph.add("aformat", f"sample_fmts=flt:channel_layouts={layout}"),
        graph.add("asetnsamples", "n=960:p=0"),
    ]
    if regenerate_pts:
        # APE can decode several audio frames from one packet timestamp.
        filters.append(graph.add("asetpts", "N/SR/TB"))
    graph.link_nodes(*filters, graph.add("abuffersink"))
    graph.configure()
    return graph


def pull_audio(graph):
    while True:
        try:
            yield graph.pull()
        except (av.BlockingIOError, av.EOFError):
            return


class OggWriter:
    """Split FFmpeg's AVIO writes at Ogg page boundaries."""

    def __init__(self, transcode):
        self.transcode = transcode
        self.partial = bytearray()
        self.header_packets = 2

    def write(self, data):
        size = len(data)
        if self.transcode.stopped.is_set():
            return size
        self.partial.extend(data)
        while len(self.partial) >= 27:
            if self.partial[:4] != b"OggS":
                raise RuntimeError("Invalid Ogg page from the muxer")
            header_size = 27 + self.partial[26]
            if len(self.partial) < header_size:
                break
            lacing = self.partial[27:header_size]
            page_size = header_size + sum(lacing)
            if len(self.partial) < page_size:
                break
            header = self.header_packets > 0
            if header:
                self.header_packets -= sum(segment < 255 for segment in lacing)
            page = bytes(self.partial[:page_size])
            del self.partial[:page_size]
            self.transcode.enqueue(header, page)
        return size


class Transcode:
    def __init__(self, volume, path, settings, track_start):
        self.downloaded = 0
        self.encoded = 0
        self.volume = volume
        self.path = path
        self.settings = settings
        self.track_metadata = None
        self.track_start = track_start
        self.duration = 0.0
        self.error = None
        self.stopped = threading.Event()
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.reader = None
        self.loop = asyncio.get_running_loop()
        self.ready = asyncio.Event()
        self.pages = queue.Queue(maxsize=MAX_PENDING_PAGES)
        self.worker = threading.Thread(target=self.produce, name="modal-audio-producer")

    def start(self):
        self.worker.start()

    def produce(self):
        try:
            with asyncio.Runner() as runner:
                reader = VolumeReader(self, runner)
                try:
                    self.encode(reader)
                finally:
                    reader.close()
                    if reader.error is not None:
                        raise reader.error
        except asyncio.CancelledError:
            pass
        except FileNotFoundError:
            self.error = (404, "Audio file not found")
        except StreamError as exc:
            self.error = (exc.status, str(exc))
        except av.FFmpegError as exc:
            LOG.warning("Audio decoding or encoding failed: %s", exc)
            self.error = (422, "Could not transcode the audio")
        except Exception as exc:
            LOG.warning("Audio read failed (%s)", type(exc).__name__)
            self.error = (502, "Could not read the audio from Modal")
        finally:
            self.done.set()
            self.loop.call_soon_threadsafe(self.ready.set)

    def encode(self, reader):
        with av.open(
            reader,
            buffer_size=MAX_CHUNK,
            io_open=reject_external_input,
            options={
                "probesize": "1048576",
                "analyzeduration": "1000000",
                "protocol_whitelist": "pipe",
            },
        ) as source:
            formats = source.format.name.split(",")
            if "matroska" in formats or ("m4a" in formats and not source.streams.video):
                raise StreamError(415, "M4A and Matroska are excluded")
            track = next(
                (audio for audio in source.streams.audio if lossless_codec(audio)), None
            )
            if track is None:
                raise StreamError(415, "No lossless audio stream found")
            decoded = source.decode(track)
            first = next(decoded, None)
            if first is None:
                raise StreamError(422, "File contained no playable audio")
            self.track_metadata = read_track_metadata(self.path, source, track, first)
            channels = len(first.layout.channels)
            layout = "mono" if channels == 1 else "stereo"
            graph = audio_filters(
                first, layout, regenerate_pts=track.codec_context.name == "ape"
            )
            with av.open(
                OggWriter(self),
                mode="w",
                format="ogg",
                buffer_size=MAX_CHUNK,
                options={"page_duration": "200000", "flush_packets": "1"},
            ) as output:
                opus = output.add_stream(
                    "libopus",
                    rate=OPUS_RATE,
                    options={
                        "vbr": "on",
                        "compression_level": str(self.settings.complexity),
                    },
                )
                opus.codec_context.format = "flt"
                opus.layout = layout
                opus.bit_rate = self.settings.bitrate
                first_pts = None

                def mux(packets):
                    nonlocal first_pts
                    for packet in packets:
                        if self.settings.clock_sync and packet.pts is not None:
                            seconds = float(packet.pts * packet.time_base)
                            if first_pts is None:
                                first_pts = seconds
                                if self.track_start is None:
                                    self.track_start = time.monotonic()
                            elapsed = seconds - first_pts
                            deadline = (
                                self.track_start + elapsed - STREAM_BUFFER_SECONDS
                            )
                            if self.stopped.wait(max(0, deadline - time.monotonic())):
                                return
                            self.duration = elapsed + float(
                                packet.duration * packet.time_base
                            )
                        output.mux(packet)

                for decoded_frame in chain((first,), decoded):
                    if self.stopped.is_set():
                        return
                    graph.push(decoded_frame)
                    for frame in pull_audio(graph):
                        mux(opus.encode(frame))
                        if self.stopped.is_set():
                            return
                if self.stopped.is_set():
                    return
                graph.push(None)
                for frame in pull_audio(graph):
                    mux(opus.encode(frame))
                    if self.stopped.is_set():
                        return
                mux(opus.encode(None))

    def enqueue(self, header, page):
        while not self.stopped.is_set():
            try:
                self.pages.put((header, page), timeout=0.1)
            except queue.Full:
                continue
            self.encoded += len(page)
            self.loop.call_soon_threadsafe(self.ready.set)
            return

    async def samples(self):
        while True:
            self.ready.clear()
            try:
                page = self.pages.get_nowait()
            except queue.Empty:
                if self.done.is_set() and self.pages.empty():
                    if self.error is not None:
                        raise StreamError(*self.error)
                    return
                await self.ready.wait()
            else:
                yield page

    def close(self):
        self.stopped.set()
        with self.lock:
            if self.reader is not None:
                loop, task = self.reader
                loop.call_soon_threadsafe(task.cancel)
        if self.worker.ident is not None:
            self.worker.join()


def reject_external_input(_url, _flags, _options):
    raise PermissionError("Media may only read from the Modal Volume stream")


def lossless_codec(audio):
    codec = audio.codec_context.codec
    return codec is not None and (
        codec.lossless or codec.canonical_name.startswith("dsd_")
    )


def read_track_metadata(path, source, track, frame):
    codec = track.codec_context
    duration = source.duration
    return {
        "path": path,
        "container": {
            "format": source.format.name,
            "description": source.format.long_name,
            "duration_seconds": (
                duration / av.time_base if duration is not None else None
            ),
            "bit_rate_bps": source.bit_rate or None,
            "tags": dict(source.metadata),
        },
        "audio": {
            "stream_index": track.index,
            "codec": codec.codec.canonical_name,
            "description": codec.codec.long_name,
            "profile": track.profile,
            "duration_seconds": (
                float(track.duration * track.time_base)
                if track.duration is not None and track.time_base
                else None
            ),
            "sample_rate_hz": frame.sample_rate,
            "channels": len(frame.layout.channels),
            "channel_layout": frame.layout.name,
            "sample_format": frame.format.name,
            "bits_per_raw_sample": codec.bits_per_raw_sample or None,
            "bit_rate_bps": codec.bit_rate or None,
            "language": track.language,
            "tags": dict(track.metadata),
        },
        "chapters": [
            {
                "id": chapter["id"],
                "start_seconds": float(chapter["start"] * chapter["time_base"]),
                "end_seconds": float(chapter["end"] * chapter["time_base"]),
                "tags": chapter["metadata"],
            }
            for chapter in source.chapters()
        ],
        "artwork": [
            {
                "stream_index": image.index,
                "codec": image.codec_context.name,
                "width": image.codec_context.width or None,
                "height": image.codec_context.height or None,
                "tags": dict(image.metadata),
            }
            for image in source.streams.video
            if image.disposition & av.stream.Disposition.attached_pic
        ],
    }


class Broadcast:
    """One active transcode and one shared window of muxed Ogg pages."""

    def __init__(self, key, volume, folders, settings):
        self.key = key
        self.volume = volume
        self.pending_tracks = deque(chain.from_iterable(folders))
        self.current_path = None
        self.settings = settings
        self.started = time.monotonic()
        self.first_byte = None
        self.sent = 0
        self.downloaded = 0
        self.encoded = 0
        self.transcode = None
        self.next_track_start = None
        self.track_metadata = None
        self.headers = ()
        self.pages = {}
        self.buffered_bytes = 0
        self.oldest = 0
        self.next_page = 0
        self.join_page = 0
        self.changed = asyncio.Event()
        self.listeners = 0
        self.running = False
        self.closing = False
        self.finished = False
        self.error = None
        self.task = asyncio.create_task(self.run())

    def notify(self):
        self.changed.set()
        self.changed = asyncio.Event()

    def publish(self, data):
        self.pages[self.next_page] = data
        self.buffered_bytes += len(data)
        self.next_page += 1
        while (
            self.buffered_bytes > MAX_SHARED_BYTES or len(self.pages) > MAX_SHARED_PAGES
        ):
            self.buffered_bytes -= len(self.pages.pop(self.oldest))
            self.oldest += 1

    def refresh_playlist(self, tracks):
        if self.closing or self.finished:
            return
        if self.current_path in tracks:
            tracks = tracks[tracks.index(self.current_path) + 1 :]
        self.pending_tracks = deque(tracks)

    async def play_track(self, path):
        stream = self.transcode = Transcode(
            self.volume, path, self.settings, self.next_track_start
        )
        headers = []
        header_bytes = 0
        try:
            stream.start()
            async with aclosing(stream.samples()) as samples:
                async for header, data in samples:
                    if header:
                        header_bytes += len(data)
                        if header_bytes > MAX_HEADER_BYTES:
                            raise StreamError(422, "Ogg headers are too large")
                        headers.append(data)
                        continue
                    if headers:
                        self.track_metadata = stream.track_metadata
                        self.headers = tuple(headers)
                        for page in headers:
                            self.publish(page)
                        headers.clear()
                        self.join_page = self.next_page
                    # Prefer a page that starts a packet and precedes EOS.
                    if not data[5] & 0x05:
                        self.join_page = self.next_page
                    self.publish(data)
                    self.notify()
            # Keep the five-second lead on one playback clock across track changes.
            if stream.track_start is not None:
                self.next_track_start = stream.track_start + stream.duration
        finally:
            cleanup = asyncio.create_task(anyio.to_thread.run_sync(stream.close))
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                await cleanup
                raise
            finally:
                self.downloaded += stream.downloaded
                self.encoded += stream.encoded
                self.transcode = None

    async def run(self):
        self.running = True
        try:
            while self.pending_tracks:
                if self.closing:
                    return
                path = self.pending_tracks.popleft()
                self.current_path = path
                before = self.next_page
                try:
                    await self.play_track(path)
                    if self.next_page == before:
                        raise StreamError(422, "File contained no playable audio")
                except StreamError as exc:
                    if (
                        self.key is not None
                        or exc.status not in (404, 415, 422)
                        or self.next_page != before
                    ):
                        raise
                    LOG.warning("Skipping an unplayable playlist entry: %s", exc)
            if not self.next_page:
                self.error = (422, "Playlist contained no playable audio")
        except StreamError as exc:
            self.error = (exc.status, str(exc))
        except Exception:
            LOG.exception("Broadcast failed")
            self.error = (500, "Broadcast failed")
        finally:
            self.finished = True
            self.notify()

    async def stop(self):
        self.closing = True
        if self.running and not self.finished:
            self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def metrics(self, now):
        stream = self.transcode
        downloaded = self.downloaded + (stream.downloaded if stream else 0)
        encoded = self.encoded + (stream.encoded if stream else 0)
        return {
            "downloaded_bytes": downloaded,
            "encoded_bytes": encoded,
            "sent_bytes": self.sent,
            "encoded_bytes_per_second": encoded / max(now - self.started, 0.001),
            "first_byte_ms": self.first_byte,
            "pending_pages": stream.pages.qsize() if stream else 0,
            "listeners": self.listeners,
            "shared_buffer_bytes": self.buffered_bytes,
            "shared_buffer_pages": len(self.pages),
        }


class AudioResponse(StreamingResponse):
    def __init__(self, broadcast, release):
        self.broadcast = broadcast
        self.cursor = max(broadcast.join_page, broadcast.oldest)
        self.ogg_headers = broadcast.headers
        self.release = release
        super().__init__(
            self.pages(),
            media_type="audio/ogg; codecs=opus",
            headers={"Cache-Control": "no-store"},
        )

    async def pages(self):
        stream = self.broadcast
        while True:
            if self.cursor < stream.oldest:
                raise StreamError(503, "Listener fell behind the broadcast")
            if self.cursor < stream.next_page:
                break
            if stream.finished:
                if stream.error is not None:
                    raise StreamError(*stream.error)
                return
            await stream.changed.wait()

        # The native muxer only emits one set of headers. RFC 7845 describes
        # replaying these before the first retained audio page at a live join.
        for header in self.ogg_headers:
            yield header
        while True:
            if self.cursor < stream.oldest:
                raise StreamError(503, "Listener fell behind the broadcast")
            if self.cursor < stream.next_page:
                page = stream.pages[self.cursor]
                self.cursor += 1
                yield page
            elif stream.finished:
                if stream.error is not None:
                    raise StreamError(*stream.error)
                return
            else:
                await stream.changed.wait()

    async def run_response(self, scope, receive, send):
        try:
            first = await anext(self.body_iterator, None)
            if first is None:
                raise StreamError(422, "File contained no playable audio")
        except StreamError as exc:
            await JSONResponse({"detail": str(exc)}, status_code=exc.status)(
                scope, receive, send
            )
            return

        await send(
            {"type": "http.response.start", "status": 200, "headers": self.raw_headers}
        )
        await self.send_audio(send, first)
        async for data in self.body_iterator:
            await self.send_audio(send, data)
        with anyio.fail_after(15):
            await send({"type": "http.response.body", "body": b"", "more_body": False})

    async def send_audio(self, send, data):
        with anyio.fail_after(15):
            await send({"type": "http.response.body", "body": data, "more_body": True})
        stream = self.broadcast
        if stream.first_byte is None:
            stream.first_byte = 1000 * (time.monotonic() - stream.started)
        stream.sent += len(data)

    async def __call__(self, scope, receive, send):
        fell_behind = False

        async def watch_disconnect():
            await self.listen_for_disconnect(receive)
            group.cancel_scope.cancel()

        async def watch_lag():
            nonlocal fell_behind
            stream = self.broadcast
            while self.cursor >= stream.oldest and not stream.finished:
                await stream.changed.wait()
            if self.cursor < stream.oldest:
                fell_behind = True
                group.cancel_scope.cancel()

        try:
            async with anyio.create_task_group() as group:
                group.start_soon(watch_disconnect)
                group.start_soon(watch_lag)
                try:
                    await self.run_response(scope, receive, send)
                except OSError:
                    pass
                finally:
                    group.cancel_scope.cancel()
            if fell_behind:
                # An incomplete chunked response makes Uvicorn close the
                # transport even if the slow client still has its socket open.
                raise StreamError(503, "Listener fell behind the broadcast")
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await self.body_iterator.aclose()
                finally:
                    await self.release(self.broadcast)


def valid_volume_path(filename):
    return not any(part in ("", ".", "..") for part in filename.split("/")) and not any(
        char == "\\" or ord(char) < 32 or ord(char) == 127 for char in filename
    )


def excluded_path(filename):
    suffix = posixpath.splitext(filename)[1].lower()
    return suffix in EXCLUDED_SUFFIXES or suffix in PLAYLIST_SUFFIXES


def validate_path(filename):
    if not valid_volume_path(filename):
        raise HTTPException(400, "Invalid volume path")
    if excluded_path(filename):
        raise HTTPException(415, "Unsupported audio container")


async def load_playlist(volume, path):
    path = path.removeprefix("/")
    if not valid_volume_path(path) or not path.lower().endswith(".m3u"):
        raise ValueError("Expected a Volume path to an .m3u playlist")
    folders = {}
    parent = posixpath.dirname(path)
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    pending = ""

    def add_entry(line):
        if len(line) > 16_384:
            raise ValueError("M3U line is too long")
        line = line.removesuffix("\r")
        if not line.strip() or line.startswith("#") or "://" in line:
            return
        candidate = (
            line.removeprefix("/")
            if line.startswith("/")
            else posixpath.join(parent, line)
        )
        candidate = posixpath.normpath(candidate)
        if valid_volume_path(candidate) and not excluded_path(candidate):
            folder = posixpath.dirname(candidate)
            folders.setdefault(folder, []).append(candidate)

    async with aclosing(volume.read_file.aio(path)) as chunks:
        while True:
            async with asyncio.timeout(90):
                block = await anext(chunks, None)
            if block is None:
                break
            begin = 0
            text = decoder.decode(block)
            while (end := text.find("\n", begin)) >= 0:
                add_entry(pending + text[begin:end])
                pending = ""
                begin = end + 1
            pending += text[begin:]
            if len(pending) > 16_384:
                raise ValueError("M3U line is too long")
    add_entry(pending + decoder.decode(b"", final=True))
    if not folders:
        raise ValueError("M3U contains no eligible media paths")
    return tuple(folders.values())


def create_app(volume, settings=Settings(), playlist=None):
    frame = av.AudioFrame(format="flt", layout="stereo", samples=960)
    frame.sample_rate = 44_100
    try:
        audio_filters(frame, "stereo")
    except av.FFmpegError as exc:
        raise RuntimeError(
            "PyAV needs FFmpeg libraries built with SoXR support"
        ) from exc
    active = {}
    clients = 0
    folders = ()
    playlist_response = JSONResponse(
        {"tracks": []}, headers={"Cache-Control": "no-store"}
    )
    playlist_refresh_lock = asyncio.Lock()
    started = time.monotonic()
    idle = asyncio.Event()
    idle.set()
    totals = {
        "downloaded_bytes": 0,
        "encoded_bytes": 0,
        "sent_bytes": 0,
        "completed_requests": 0,
    }

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal folders, playlist_response
        if playlist is not None:
            try:
                folders = await load_playlist(volume, playlist)
                tracks = list(dict.fromkeys(chain.from_iterable(folders)))
                playlist_response = JSONResponse(
                    {"tracks": tracks}, headers={"Cache-Control": "no-store"}
                )
            except Exception as exc:
                raise RuntimeError(f"Could not load the Modal playlist: {exc}") from exc
        yield
        # Uvicorn can enter lifespan shutdown while cancelled requests are
        # still flushing their pipelines and joining their producers.
        await idle.wait()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    async def release(broadcast):
        nonlocal clients
        clients -= 1
        broadcast.listeners -= 1
        totals["completed_requests"] += 1
        if broadcast.listeners:
            return
        await broadcast.stop()
        del active[broadcast.key]
        if not active:
            idle.set()
        totals["downloaded_bytes"] += broadcast.downloaded
        totals["encoded_bytes"] += broadcast.encoded
        totals["sent_bytes"] += broadcast.sent
        if settings.metrics:
            LOG.info("Broadcast released %s", broadcast.metrics(time.monotonic()))

    def join(key, groups=None):
        nonlocal clients
        if clients >= settings.max_clients:
            raise HTTPException(
                503, "All listener slots are in use", headers={"Retry-After": "1"}
            )
        broadcast = active.get(key)
        if broadcast is None:
            if len(active) >= settings.max_streams:
                raise HTTPException(
                    503, "All stream slots are in use", headers={"Retry-After": "1"}
                )
            selected_groups = groups
            if selected_groups is None:
                selected_groups = (
                    random.sample(folders, len(folders)) if key is None else ((key,),)
                )
            broadcast = Broadcast(key, volume, selected_groups, settings)
            active[key] = broadcast
            idle.clear()
        elif broadcast.finished or broadcast.closing:
            raise HTTPException(
                503, "Broadcast is ending", headers={"Retry-After": "1"}
            )
        broadcast.listeners += 1
        clients += 1
        return AudioResponse(broadcast, release)

    def player():
        index = PLAYER_DIR / "index.html"
        if not index.is_file():
            raise HTTPException(503, "The web player has not been built")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    if (PLAYER_DIR / "assets").is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=PLAYER_DIR / "assets"),
            name="player-assets",
        )

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon():
        icon = PLAYER_DIR / "favicon.svg"
        if not icon.is_file():
            raise HTTPException(404, "Player favicon is unavailable")
        return FileResponse(icon, media_type="image/svg+xml")

    @app.get("/")
    async def play_playlist():
        return player()

    @app.get("/stream")
    async def stream_playlist(track: str | None = None):
        if not folders:
            raise HTTPException(404, "No playlist configured")
        if track is not None:
            ordered_tracks = list(chain.from_iterable(folders))
            try:
                start = ordered_tracks.index(track)
            except ValueError as exc:
                raise HTTPException(404, "Track is not in the playlist") from exc
            selected_groups = tuple((path,) for path in ordered_tracks[start:])
            return join(track, selected_groups)
        return join(None)

    @app.get("/path={filename:path}")
    async def play(filename: str):
        validate_path(filename)
        return player()

    @app.get("/metadata")
    async def metadata():
        return JSONResponse(
            {
                "streams": [
                    {
                        "mode": "playlist" if broadcast.key is None else "file",
                        "track": broadcast.track_metadata,
                    }
                    for broadcast in active.values()
                    if broadcast.listeners
                ]
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/playlist")
    async def list_playlist():
        return playlist_response

    @app.post("/playlist/refresh")
    async def refresh_playlist():
        nonlocal folders, playlist_response
        if playlist is None:
            raise HTTPException(503, "No Modal playlist is configured")
        async with playlist_refresh_lock:
            try:
                refreshed_folders = await load_playlist(volume, playlist)
            except Exception as exc:
                LOG.warning("Could not refresh the Modal playlist: %s", exc)
                raise HTTPException(
                    502, "Could not refresh the Modal playlist"
                ) from exc
            folders = refreshed_folders
            tracks = list(dict.fromkeys(chain.from_iterable(folders)))
            playlist_response = JSONResponse(
                {"tracks": tracks}, headers={"Cache-Control": "no-store"}
            )
            for broadcast in active.values():
                broadcast.refresh_playlist(tracks)
            return playlist_response

    if settings.metrics:

        @app.get("/metrics")
        async def metrics():
            now = time.monotonic()
            usage = resource.getrusage(resource.RUSAGE_SELF)
            with open("/proc/self/status", encoding="ascii") as status:
                memory = {
                    line.split()[0]: int(line.split()[1]) * 1024
                    for line in status
                    if line.startswith(("VmRSS:", "VmHWM:"))
                }
            streams = [broadcast.metrics(now) for broadcast in active.values()]
            return {
                "rss_bytes": memory["VmRSS:"],
                "peak_rss_bytes": max(memory["VmHWM:"], memory["VmRSS:"]),
                "cpu_seconds": usage.ru_utime + usage.ru_stime,
                "uptime_seconds": now - started,
                "active_streams": len(streams),
                "active_clients": clients,
                "completed_requests": totals["completed_requests"],
                "streams": streams,
                **{
                    key: totals[key] + sum(stream[key] for stream in streams)
                    for key in ("downloaded_bytes", "encoded_bytes", "sent_bytes")
                },
            }

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--volume", default=os.getenv("MODAL_VOLUME"))
    parser.add_argument("--playlist", metavar="VOLUME_PATH")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--bitrate", type=int, default=256_000)
    parser.add_argument("--complexity", type=int, default=10)
    parser.add_argument("--chunk-size", type=int, default=MAX_CHUNK)
    parser.add_argument("--max-streams", type=int, default=2)
    parser.add_argument("--max-clients", type=int, default=16)
    parser.add_argument("--metrics", action="store_true")
    args = parser.parse_args()
    if not args.volume:
        parser.error("set --volume or MODAL_VOLUME")
    for name, low, high in (
        ("port", 1, 65535),
        ("bitrate", 4000, 650000),
        ("complexity", 0, 10),
        ("chunk_size", 4, MAX_CHUNK),
        ("max_streams", 1, None),
        ("max_clients", 1, None),
    ):
        value = getattr(args, name)
        if value < low or (high is not None and value > high):
            parser.error(
                f"--{name.replace('_', '-')} must be "
                + (
                    f"between {low} and {high}"
                    if high is not None
                    else f"at least {low}"
                )
            )

    volume = modal.Volume.from_name(args.volume)
    settings = Settings(
        bitrate=args.bitrate,
        complexity=args.complexity,
        chunk_size=args.chunk_size,
        max_streams=args.max_streams,
        max_clients=args.max_clients,
        metrics=args.metrics,
    )
    try:
        app = create_app(volume, settings, playlist=args.playlist)
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    uvicorn.run(app, host=args.host, port=args.port, timeout_graceful_shutdown=5)


if __name__ == "__main__":
    main()
