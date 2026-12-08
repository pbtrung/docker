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
unset NGINX_USER NGINX_PASSWORD

mpd_dir=/data/mpd
mkdir -p "$mpd_dir" /data/modal /data/mympd/cache
if [ ! -e /data/modal/fetch_data.py ] && [ ! -L /data/modal/fetch_data.py ]; then
    ln -s /usr/local/bin/fetch_data.py /data/modal/fetch_data.py
fi

mkdir -p "$mpd_dir/music" "$mpd_dir/playlists"
chown -h mpd:mpd /data "$mpd_dir" "$mpd_dir/music" "$mpd_dir/playlists" /data/mympd /data/mympd/cache

for file in "$mpd_dir/database" "$mpd_dir/state"; do
    if [ -f "$file" ]; then
        chown -h mpd:mpd "$file"
    fi
done

mpd_pid= mympd_pid= nginx_pid= fetch_pid=

stop_services() {
    trap '' INT TERM
    for pid in "$fetch_pid" "$nginx_pid" "$mympd_pid" "$mpd_pid"; do
        if [ -n "$pid" ]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    wait
}

trap 'stop_services; exit 0' INT TERM

if [ -n "${MODAL_TOKEN_ID:-}" ] && [ -n "${MODAL_TOKEN_SECRET:-}" ]; then
    /usr/local/bin/fetch_data.py &
    fetch_pid=$!
else
    printf '%s\n' 'Automatic Modal playback needs MODAL_TOKEN_ID and MODAL_TOKEN_SECRET' >&2
fi
env -u MODAL_TOKEN_ID -u MODAL_TOKEN_SECRET su-exec mpd:mpd "$@" &
mpd_pid=$!

MPD_HOST=127.0.0.1 MPD_PORT=6600 MYMPD_HTTP=true MYMPD_HTTP_HOST=127.0.0.1 \
    MYMPD_HTTP_PORT=8081 MYMPD_SSL=false \
    env -u MODAL_TOKEN_ID -u MODAL_TOKEN_SECRET \
    su-exec mpd:mpd mympd --workdir /data/mympd --cachedir /data/mympd/cache &
mympd_pid=$!

env -u MODAL_TOKEN_ID -u MODAL_TOKEN_SECRET nginx -g 'daemon off;' &
nginx_pid=$!

# The fetcher retries independently of the web and playback services.
status=0
wait -n "$mpd_pid" "$mympd_pid" "$nginx_pid" || status=$?
stop_services
exit "$status"
