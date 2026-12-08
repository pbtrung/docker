#!/bin/sh
set -eu

wget -q -T 2 -O /dev/null http://127.0.0.1:8080/healthz
wget -q -T 2 -O /dev/null http://127.0.0.1:8081/
mpc --host=127.0.0.1 --port=6600 status >/dev/null
