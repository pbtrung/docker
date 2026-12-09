#!/bin/sh
set -eu

wget -q -T 2 -O /dev/null http://127.0.0.1:8080/healthz
exec wget -q -T 2 -O /dev/null http://127.0.0.1:8000/metadata
