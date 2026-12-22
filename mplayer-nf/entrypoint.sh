#!/bin/bash
set -eu

if [[ $# -eq 1 && ${1:-} == --version ]]; then
    exec mplayer --version
fi

: "${MODAL_TOKEN_ID:?Set MODAL_TOKEN_ID}"
: "${MODAL_TOKEN_SECRET:?Set MODAL_TOKEN_SECRET}"
: "${NGINX_USER:?Set NGINX_USER}"
: "${NGINX_PASSWORD:?Set NGINX_PASSWORD}"

case "$NGINX_USER" in
    \#*|*:*|*[[:cntrl:]]*)
        printf '%s\n' 'NGINX_USER must not start with # or contain colons or control characters' >&2
        exit 1
        ;;
esac
case "$NGINX_PASSWORD" in
    *[[:cntrl:]]*)
        printf '%s\n' 'NGINX_PASSWORD must not contain control characters' >&2
        exit 1
        ;;
esac
if [ "$(printf '%s' "$NGINX_PASSWORD" | wc -c)" -gt 72 ]; then
    printf '%s\n' 'NGINX_PASSWORD exceeds the bcrypt limit of 72 bytes' >&2
    exit 1
fi

(
    umask 077
    printf '%s\n' "$NGINX_PASSWORD" | htpasswd -niB -- "$NGINX_USER" > /run/mplayer-nginx/htpasswd
)
unset NGINX_USER NGINX_PASSWORD

player_pid=
nginx_pid=

stop_children() {
    trap '' TERM INT
    if [[ -n "$player_pid" ]]; then kill "$player_pid" 2>/dev/null || true; fi
    if [[ -n "$nginx_pid" ]]; then kill "$nginx_pid" 2>/dev/null || true; fi
    wait || true
}

trap 'stop_children; exit 0' TERM INT

mplayer "$@" &
player_pid=$!
unset MODAL_TOKEN_ID MODAL_TOKEN_SECRET

nginx -e stderr -p /run/mplayer-nginx/ -c /etc/nginx/nginx.conf &
nginx_pid=$!

status=0
wait -n "$player_pid" "$nginx_pid" || status=$?
printf 'mplayer or nginx exited with status %s\n' "$status" >&2
stop_children
exit "$((status == 0 ? 1 : status))"
