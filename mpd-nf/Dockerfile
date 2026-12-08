FROM alpine:edge

RUN addgroup -g 1000 mpd && \
    adduser -D -H -h /data/mpd -u 1000 -G mpd mpd && \
    apk update && \
    apk --no-cache upgrade && \
    apk --no-cache add apache2-utils ca-certificates mimalloc3 mpd mympd nginx py3-pip su-exec tini && \
    python3 -m venv --without-pip /opt/modal && \
    python3 -m pip --python /opt/modal install --no-cache-dir modal python-mpd2 && \
    python3 -m pip cache purge

ENV PATH="/opt/modal/bin:${PATH}" \
    LD_PRELOAD=/usr/lib/libmimalloc.so.3 \
    MIMALLOC_PURGE_DELAY=10 \
    PYTHONMALLOC=malloc
COPY mpd.conf /etc/mpd.conf
COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint.sh /usr/local/bin/mpd-entrypoint
COPY --chmod=755 healthcheck.sh /usr/local/bin/mpd-healthcheck
COPY --chmod=755 fetch_data.py /usr/local/bin/fetch_data.py

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["/usr/local/bin/mpd-healthcheck"]
ENTRYPOINT ["/sbin/tini", "--", "/bin/sh", "/usr/local/bin/mpd-entrypoint"]
CMD ["mpd", "--no-daemon", "--stderr", "/etc/mpd.conf"]
