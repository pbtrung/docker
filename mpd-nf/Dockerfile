FROM alpine:edge AS base

RUN apk upgrade --no-cache && \
    apk add --no-cache ca-certificates ffmpeg python3

FROM base AS builder

COPY requirements.txt /tmp/stream-requirements.txt
RUN apk add --no-cache build-base pkgconf python3-dev ffmpeg-dev py3-pip && \
    python3 -m venv --without-pip /opt/stream && \
    python3 -m pip --python /opt/stream install --no-cache-dir -r /tmp/stream-requirements.txt

FROM node:current-alpine AS player-builder

WORKDIR /player
COPY player/package.json player/package-lock.json ./
RUN npm ci --include=dev
COPY player/ ./
RUN npm run build

FROM base

RUN addgroup -g 1000 stream && \
    adduser -D -H -h /nonexistent -u 1000 -G stream stream && \
    apk add --no-cache apache2-utils mimalloc3 nginx su-exec tini

COPY --from=builder /opt/stream /opt/stream

ENV PATH="/opt/stream/bin:${PATH}" \
    LD_PRELOAD=/usr/lib/libmimalloc.so.3 \
    MIMALLOC_PURGE_DELAY=10 \
    PYTHONMALLOC=malloc

COPY stream.py /usr/local/bin/stream.py
COPY --from=player-builder /player/dist /usr/local/bin/player/dist
COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint.sh /usr/local/bin/stream-entrypoint
COPY --chmod=755 healthcheck.sh /usr/local/bin/stream-healthcheck

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["/usr/local/bin/stream-healthcheck"]
ENTRYPOINT ["/sbin/tini", "-s", "--", "/bin/sh", "/usr/local/bin/stream-entrypoint"]
