#!/bin/sh
set -eu

: "${NGINX_USER:?Set NGINX_USER for HTTP Basic authentication}"
: "${NGINX_PASSWORD:?Set NGINX_PASSWORD for HTTP Basic authentication}"
: "${MODAL_TOKEN_ID:?Set MODAL_TOKEN_ID for Modal authentication}"
: "${MODAL_TOKEN_SECRET:?Set MODAL_TOKEN_SECRET for Modal authentication}"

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

mkdir -p /run/stream-nginx
(
    umask 027
    printf '%s' "$NGINX_PASSWORD" | htpasswd -niB -- "$NGINX_USER" > /run/stream-nginx/htpasswd
)
chown root:nginx /run/stream-nginx/htpasswd
unset NGINX_USER NGINX_PASSWORD

stream_pid= nginx_pid=
stop_services() {
    trap '' INT TERM
    for pid in "$nginx_pid" "$stream_pid"; do
        if [ -n "$pid" ]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    wait
}
trap 'stop_services; exit 0' INT TERM

MODAL_CONFIG_PATH=/dev/null su-exec stream:stream python3 -X cpu_count=1 /usr/local/bin/stream.py \
    --volume "${MODAL_VOLUME:-tor}" --playlist "${MODAL_PLAYLIST:-playlist.m3u}" \
    --host 127.0.0.1 --port 8000 --max-streams 1 --max-clients 20 --metrics &
stream_pid=$!
unset MODAL_TOKEN_ID MODAL_TOKEN_SECRET

nginx -g 'daemon off;' &
nginx_pid=$!

status=0
wait -n "$stream_pid" "$nginx_pid" || status=$?
stop_services
exit "$status"
