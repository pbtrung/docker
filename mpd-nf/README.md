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

Open `/stream` with a player that supports HTTP Basic authentication and Ogg Opus. `/stream/default` and `/play` are equivalent. The first listener starts a randomly chosen folder from the playlist and hears its tracks in playlist order. Other listeners opening the same URL join that broadcast. The response ends after the chosen folder finishes. A new request after the broadcast ends selects a new folder.

| Path | Response |
| --- | --- |
| `/stream`, `/stream/default`, `/play` | Shared playlist broadcast |
| `/play/<volume-path>` | Broadcast a specific lossless file |
| `/metadata` | JSON metadata for the current track |
| `/metrics` | JSON process and streaming metrics |

The service supports up to 5 concurrent broadcasts and 20 concurrent listeners total. Starting a new broadcast or joining an existing one returns HTTP `503` when the required slot is unavailable. The server streams files from Modal and does not need a persistent volume. Restart the service to load changes to the M3U.

## Health checks

Set the Northflank CMD probe to `/usr/local/bin/stream-healthcheck` with a 30-second initial delay, 30-second interval, 5-second timeout, and 3 maximum failures. This checks nginx and the local streaming application. The public `/healthz` endpoint checks nginx without authentication. [Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)
