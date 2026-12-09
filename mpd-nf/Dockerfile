FROM alpine:edge

COPY requirements.txt /tmp/stream-requirements.txt
RUN addgroup -g 1000 stream && \
    adduser -D -H -h /nonexistent -u 1000 -G stream stream && \
    apk upgrade --no-cache && \
    apk add --no-cache apache2-utils ca-certificates ffmpeg mimalloc3 nginx py3-pip su-exec tini && \
    apk add --no-cache --virtual .pyav-build-deps build-base pkgconf python3-dev ffmpeg-dev && \
    python3 -m venv --without-pip /opt/stream && \
    python3 -m pip --python /opt/stream install --no-cache-dir -r /tmp/stream-requirements.txt && \
    apk del .pyav-build-deps

ENV PATH="/opt/stream/bin:${PATH}" \
    LD_PRELOAD=/usr/lib/libmimalloc.so.3 \
    MIMALLOC_PURGE_DELAY=10 \
    PYTHONMALLOC=malloc

COPY stream.py /usr/local/bin/stream.py
COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint.sh /usr/local/bin/stream-entrypoint
COPY --chmod=755 healthcheck.sh /usr/local/bin/stream-healthcheck

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["/usr/local/bin/stream-healthcheck"]
ENTRYPOINT ["/sbin/tini", "--", "/bin/sh", "/usr/local/bin/stream-entrypoint"]
