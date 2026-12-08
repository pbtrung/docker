#!/bin/sh
set -eu

wget -q -T 2 -O /dev/null http://127.0.0.1:8080/healthz
wget -q -T 2 -O /dev/null http://127.0.0.1:8081/
exec python3 -c '
from mpd import MPDClient

client = MPDClient()
client.timeout = 2
client.connect("127.0.0.1", 6600)
try:
    client.status()
finally:
    client.disconnect()
'
