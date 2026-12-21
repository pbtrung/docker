#!/bin/bash
set -eu

: "${MODAL_TOKEN_ID:?Set MODAL_TOKEN_ID}"
: "${MODAL_TOKEN_SECRET:?Set MODAL_TOKEN_SECRET}"
: "${CF_TUNNEL_TOKEN:?Set CF_TUNNEL_TOKEN}"

player_pid=
tunnel_pid=

stop_children() {
    trap '' TERM INT
    if [[ -n "$player_pid" ]]; then kill "$player_pid" 2>/dev/null || true; fi
    if [[ -n "$tunnel_pid" ]]; then kill "$tunnel_pid" 2>/dev/null || true; fi
    wait || true
}

trap 'stop_children; exit 0' TERM INT

env -u CF_TUNNEL_TOKEN -u TUNNEL_TOKEN \
    LD_PRELOAD=/usr/lib/libmimalloc.so.3 \
    MIMALLOC_ALLOW_THP=0 \
    MIMALLOC_PURGE_DECOMMITS=1 \
    MIMALLOC_PURGE_DELAY=10 \
    mplayer "$@" &
player_pid=$!
TUNNEL_TOKEN="$CF_TUNNEL_TOKEN" env -u CF_TUNNEL_TOKEN -u MODAL_TOKEN_ID -u MODAL_TOKEN_SECRET \
    cloudflared tunnel --no-autoupdate run &
tunnel_pid=$!
unset CF_TUNNEL_TOKEN MODAL_TOKEN_ID MODAL_TOKEN_SECRET

status=0
wait -n "$player_pid" "$tunnel_pid" || status=$?
printf 'mplayer or cloudflared exited with status %s\n' "$status" >&2
stop_children
exit "$((status == 0 ? 1 : status))"
