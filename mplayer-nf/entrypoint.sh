#!/bin/sh
set -eu

if [ "$#" -eq 1 ] && [ "$1" = "--version" ]; then
    exec mplayer --version
fi

: "${MODAL_TOKEN_ID:?Set MODAL_TOKEN_ID}"
: "${MODAL_TOKEN_SECRET:?Set MODAL_TOKEN_SECRET}"
: "${CF_ACCESS_CLIENT_ID:?Set CF_ACCESS_CLIENT_ID}"
: "${CF_ACCESS_CLIENT_SECRET:?Set CF_ACCESS_CLIENT_SECRET}"
: "${INGEST_TOKEN:?Set INGEST_TOKEN}"
: "${CF_INGEST_URL:?Set CF_INGEST_URL}"
: "${INGEST_PSK:?Set INGEST_PSK}"

exec mplayer --cf-ingest "$CF_INGEST_URL" --psk "$INGEST_PSK" --encoder opus "$@"
