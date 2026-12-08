#!/bin/sh
set -eu

mkdir -p /data/music /data/playlists
chown -h mpd:mpd /data /data/music /data/playlists

for file in /data/database /data/state; do
    if [ -f "$file" ]; then
        chown -h mpd:mpd "$file"
    fi
done

exec su-exec mpd:mpd "$@"
