# MPD on Northflank

In Northflank, set the Dockerfile path to `/mpd-nf/Dockerfile` and the build context to `/mpd-nf`. Configure port `8080` as public HTTP and use the Northflank HTTPS URL to connect. nginx serves myMPD at `/`, including its WebSocket connection, and MPD’s Ogg Opus stream at `/stream`. The fetcher and the health check connect to MPD through `python-mpd2` at `127.0.0.1:6600`. [Dockerfile builds](https://northflank.com/docs/v1/application/build/build-with-a-dockerfile) · [Port configuration](https://northflank.com/docs/v1/application/network/configure-ports)

Set `NGINX_USER` and `NGINX_PASSWORD` as runtime secrets before deploying. Both the web UI and stream require these credentials. The password can be up to 72 bytes. nginx allows 10 requests per second per public client with a burst of 50 and 60 requests per second per container with a burst of 120. Excess requests receive HTTP `429`. [Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets) · [nginx rate limiting](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)

To listen in myMPD, enable **Local playback** in settings and set **Stream URI** to your Northflank HTTPS URL followed by `/stream`. You can also open that URL in a media player that supports HTTP Basic authentication and Ogg Opus. [myMPD local playback](https://jcorporation.github.io/myMPD/060-references/local-playback)

## Health checks

In Northflank, add a **CMD liveness probe** with command `/usr/local/bin/mpd-healthcheck`. Use a 15-second initial delay, 30-second interval, 5-second timeout, and 3 maximum failures. The command checks nginx, myMPD, and MPD without requiring active playback. For an HTTP probe of nginx, use port `8080` and `/healthz`, which requires no credentials. [Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)

## Persistent volume

Set the volume's **Container mount path** to `/data`. For a dedicated volume, leave **Volume mount path** blank to mount its root. The container creates `/data/mpd/music` and `/data/mpd/playlists` on startup and runs MPD as `mpd:mpd` with UID/GID `1000:1000`. [Northflank persistent volumes](https://northflank.com/docs/v1/application/databases-and-persistence/add-a-volume)

MPD stores its library database, playback state, and saved playlists under `/data/mpd`. myMPD stores its settings and cache under `/data/mympd`.

## Authenticate Modal

1. In the Northflank service's **Environment** settings, add `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` as runtime secrets. Use the token ID and secret from the same Modal API token. The Modal CLI reads both variables directly. [Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets) · [Modal token configuration](https://modal.com/docs/sdk/py/latest/config)

2. Save the runtime secrets and redeploy the service. Open **Shell access** for the running container and run `modal app list` to verify authentication. [Northflank shell access](https://northflank.com/docs/v1/application/run/access-running-containers-locally) · [Modal app list](https://modal.com/docs/cli/latest/app#modal-app-list)

## Play the Modal volume continuously

The container starts `/usr/local/bin/fetch_data.py` automatically when both Modal runtime tokens are set. The fetcher downloads `playlist.m3u` from the Modal volume `tor` and expects one volume-relative track path per playlist entry. It shuffles groups by each track’s immediate parent directory and retains track order within each group. A leaf folder that fits in a 1 GB batch is downloaded intact. Larger folders are split between tracks, and a single file over 1 GB gets its own batch. [Modal volume downloads](https://modal.com/docs/cli/latest/volume#modal-volume-get)

Put `#EXTBYT:12345678` above a track path to supply its size in bytes. The script uses that size to plan batches and verify downloads. It reads sizes from Modal for untagged tracks and for extra files included in whole-folder downloads.

**Each fetcher startup discards the local playlist and saved fetch state, stops playback, clears the MPD queue, and deletes all contents of `/data/mpd/music` and `/data/modal/cache`.** Keep any permanent music outside those directories. Startup downloads a fresh `playlist.m3u` from Modal, shuffles it, and starts at the first batch.

The script downloads directly into `/data/modal/cache` and moves the ready files into `/data/mpd/music` for playback. It downloads one batch ahead while MPD plays. Look for `Finished batch of … tracks` in the Northflank container logs. The fetcher confirms that MPD reached a short silent end marker before advancing its saved position. MPD keeps the HTTP output open between batches. Allow space for two batches. While the fetcher is running, it uses the shuffle order and position saved under `/data/modal/.fetch-data` to retry the first unfinished batch after an error.

After updating `playlist.m3u` on Modal, run `/data/modal/fetch_data.py --refresh` from a second container shell. The command downloads and validates the playlist immediately. While MPD finishes the current batch, the fetcher cancels the old prefetch, shuffles the new playlist by folder, saves the new schedule at position zero under `/data/modal/.fetch-data`, and downloads the first new batch. Playback switches to that batch once the current batch finishes and the download is ready. The fetcher logs and skips unavailable or unindexed tracks. Download or playback failures are retried independently of MPD, myMPD, and nginx.
