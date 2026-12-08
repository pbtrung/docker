FROM alpine:edge

RUN addgroup -g 1000 mpd && \
    adduser -D -H -h /data -u 1000 -G mpd mpd && \
    apk update && \
    apk --no-cache upgrade && \
    apk --no-cache add ca-certificates mpd mpc py3-pip su-exec && \
    python3 -m venv --without-pip /opt/modal && \
    python3 -m pip --python /opt/modal install --no-cache-dir modal

ENV PATH="/opt/modal/bin:${PATH}"
COPY mpd.conf /etc/mpd.conf
COPY entrypoint.sh /usr/local/bin/mpd-entrypoint

EXPOSE 8080
ENTRYPOINT ["/bin/sh", "/usr/local/bin/mpd-entrypoint"]
CMD ["mpd", "--no-daemon", "--stderr", "/etc/mpd.conf"]
