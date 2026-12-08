#!/bin/sh
set -eu

: "${NGINX_USER:?Set NGINX_USER for HTTP Basic authentication}"
: "${NGINX_PASSWORD:?Set NGINX_PASSWORD for HTTP Basic authentication}"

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

mkdir -p /run/mpd-nginx
(
    umask 027
    printf '%s' "$NGINX_PASSWORD" | htpasswd -niB -- "$NGINX_USER" > /run/mpd-nginx/htpasswd
)
chown root:nginx /run/mpd-nginx/htpasswd
unset NGINX_USER NGINX_PASSWORD MODAL_TOKEN_ID MODAL_TOKEN_SECRET

mkdir -p /data/music /data/playlists /data/mympd/cache
chown -h mpd:mpd /data /data/music /data/playlists /data/mympd /data/mympd/cache

for file in /data/database /data/state; do
    if [ -f "$file" ]; then
        chown -h mpd:mpd "$file"
    fi
done

mpd_pid= mympd_pid= nginx_pid=

stop_services() {
    trap '' INT TERM
    for pid in "$nginx_pid" "$mympd_pid" "$mpd_pid"; do
        if [ -n "$pid" ]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    wait
}

trap 'stop_services; exit 0' INT TERM

su-exec mpd:mpd "$@" &
mpd_pid=$!

MPD_HOST=127.0.0.1 MPD_PORT=6600 MYMPD_HTTP=true MYMPD_HTTP_HOST=127.0.0.1 \
    MYMPD_HTTP_PORT=8081 MYMPD_SSL=false \
    su-exec mpd:mpd mympd --workdir /data/mympd --cachedir /data/mympd/cache &
mympd_pid=$!

nginx -g 'daemon off;' &
nginx_pid=$!

# Let Northflank restart the container if a service exits.
status=0
wait -n "$mpd_pid" "$mympd_pid" "$nginx_pid" || status=$?
stop_services
exit "$status"
