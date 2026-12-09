# Modal audio streaming on Northflank

Set the Northflank Dockerfile path to `/mpd-nf/Dockerfile` and the build context to `/mpd-nf`. Publish port `8080` as public HTTP and use the Northflank HTTPS URL. nginx authenticates clients and proxies requests to a PyAV streaming server bound to `127.0.0.1:8000`. [Northflank Dockerfile builds](https://northflank.com/docs/v1/application/build/build-with-a-dockerfile) · [Northflank port configuration](https://northflank.com/docs/v1/application/network/configure-ports)

## Runtime configuration

Set these values in the service's environment. Store the credentials as runtime secrets.

| Variable | Purpose |
| --- | --- |
| `MODAL_TOKEN_ID` | Modal API token ID, required |
| `MODAL_TOKEN_SECRET` | Secret for that same Modal API token, required |
| `MODAL_VOLUME` | Existing Modal Volume name, defaults to `tor` |
| `MODAL_PLAYLIST` | UTF-8 M3U path inside the Volume, defaults to `playlist.m3u` |
| `NGINX_USER` | HTTP Basic authentication username, required |
| `NGINX_PASSWORD` | HTTP Basic authentication password, required and at most 72 bytes |

The Modal SDK reads its credentials directly from the runtime environment. The image uses an empty Modal configuration path. nginx receives neither the Modal tokens nor the Basic authentication environment variables. [Modal configuration](https://modal.com/docs/sdk/py/latest/config) · [Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets)

## Listen

Open `/` for the web player and press **Play** to hear a randomly selected playlist folder in track order. Open `/path=<volume-path>` to play a specific lossless file. Percent-encode characters such as `#`, `?`, and `%` in file URLs. Listeners on the same source share a broadcast. The playlist response ends after the chosen folder finishes, and a fresh broadcast selects a new folder.

| Path | Response |
| --- | --- |
| `/` | Web player for the random playlist |
| `/path=<volume-path>` | Web player for a specific lossless file |
| `/stream` | Raw Ogg Opus for VLC, mpv, and other audio players |
| `/playlist` | JSON list of playable paths from the configured M3U |
| `/metadata` | JSON metadata for the current track |
| `/metrics` | JSON process and streaming metrics |

The service supports one broadcast with up to 20 concurrent listeners. Starting another broadcast or joining a full broadcast returns HTTP `503` until a slot is available. Playlist playback starts with a random folder, plays its tracks in order, then continues through the remaining folders. The server sends up to five seconds of audio ahead of playback so players can buffer it. The server streams files from Modal and does not need a persistent volume. Restart the service to load changes to the M3U.

Search the playlist by track or folder name and select a result to play it. The web player polls `/metadata` and `/metrics` every five seconds and shows the latest statistics in a table. `/stream` picks a random playlist folder and serves its audio as Ogg Opus for external players.

## Player development

Run `npm ci` from `mpd-nf/player`, then `npm run dev` alongside the stream server on `127.0.0.1:8000` with `--metrics`. Vite proxies the audio, playlist, and telemetry requests. Run `npm run build` to produce the bundle that the Python server serves. Use `npm test`, `npm run lint`, and `npm run format:check` for local checks, or `npm run format` to format the source.

## Health checks

Set the Northflank CMD probe to `/usr/local/bin/stream-healthcheck` with a 30-second initial delay, 30-second interval, 5-second timeout, and 3 maximum failures. This checks nginx and the local streaming application. The public `/healthz` endpoint checks nginx without authentication. [Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)
