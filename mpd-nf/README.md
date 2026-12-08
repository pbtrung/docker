# MPD on Northflank

In Northflank, set the Dockerfile path to `/mpd-nf/Dockerfile` and the build context to `/mpd-nf`. Configure port `8080` as public HTTP and use the Northflank HTTPS URL to connect. nginx serves myMPD at `/`, including its WebSocket connection, and MPD’s Ogg Opus stream at `/stream`. MPD control remains available to `mpc` at `127.0.0.1:6600` in the container shell. [Dockerfile builds](https://northflank.com/docs/v1/application/build/build-with-a-dockerfile) · [Port configuration](https://northflank.com/docs/v1/application/network/configure-ports)

Set `NGINX_USER` and `NGINX_PASSWORD` as runtime secrets before deploying. Both the web UI and stream require these credentials. The password can be up to 72 bytes. nginx allows 10 requests per second per public client with a burst of 50 and 60 requests per second per container with a burst of 120. Excess requests receive HTTP `429`. [Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets) · [nginx rate limiting](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)

To listen in myMPD, enable **Local playback** in settings and set **Stream URI** to your Northflank HTTPS URL followed by `/stream`. You can also open that URL in a media player that supports HTTP Basic authentication and Ogg Opus. [myMPD local playback](https://jcorporation.github.io/myMPD/060-references/local-playback)

## Health checks

In Northflank, add a **CMD liveness probe** with command `/usr/local/bin/mpd-healthcheck`. Use a 15-second initial delay, 30-second interval, 5-second timeout, and 3 maximum failures. The command checks nginx, myMPD, and MPD without requiring active playback. For an HTTP probe of nginx, use port `8080` and `/healthz`, which requires no credentials. [Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)

## Persistent volume

Set the volume's **Container mount path** to `/data`. For a dedicated volume, leave **Volume mount path** blank to mount its root. The container creates `/data/music` and `/data/playlists` on startup and runs MPD as `mpd:mpd` with UID/GID `1000:1000`. [Northflank persistent volumes](https://northflank.com/docs/v1/application/databases-and-persistence/add-a-volume)

Put audio files under `/data/music` and give UID `1000` read access to them. Run `mpc update` from the container shell after adding files. MPD stores its library database, playback state, and saved playlists on the volume. myMPD stores its settings and cache under `/data/mympd`.

## Authenticate Modal

1. In the Northflank service's **Environment** settings, add `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` as runtime secrets. Use the token ID and secret from the same Modal API token. The Modal CLI reads both variables directly. [Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets) · [Modal token configuration](https://modal.com/docs/sdk/py/latest/config)

2. Save the runtime secrets and redeploy the service. Open **Shell access** for the running container and run `modal app list` to verify authentication. [Northflank shell access](https://northflank.com/docs/v1/application/run/access-running-containers-locally) · [Modal app list](https://modal.com/docs/cli/latest/app#modal-app-list)
