# MPD on Northflank

In Northflank, set the Dockerfile path to `/mpd-nf/Dockerfile` and the build context to `/mpd-nf`. Configure `8080` as an HTTP port and make it public if you want external listeners. Use `mpc` in the container shell to control MPD on `127.0.0.1:6600`. [Dockerfile builds](https://northflank.com/docs/v1/application/build/build-with-a-dockerfile) · [Port configuration](https://northflank.com/docs/v1/application/network/configure-ports)

## Persistent volume

Set the volume's **Container mount path** to `/data`. For a dedicated volume, leave **Volume mount path** blank to mount its root. The container creates `/data/music` and `/data/playlists` on startup and runs MPD as `mpd:mpd` with UID/GID `1000:1000`. [Northflank persistent volumes](https://northflank.com/docs/v1/application/databases-and-persistence/add-a-volume)

Put audio files under `/data/music` and give UID `1000` read access to them. Run `mpc update` from the container shell after adding files. MPD stores its library database, playback state, and saved playlists on the volume.

## Authenticate Modal

1. In the Northflank service's **Environment** settings, add `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` as runtime secrets. Use the token ID and secret from the same Modal API token. The Modal CLI reads both variables directly. [Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets) · [Modal token configuration](https://modal.com/docs/sdk/py/latest/config)

2. Save the runtime secrets and redeploy the service. Open **Shell access** for the running container and run `modal app list` to verify authentication. [Northflank shell access](https://northflank.com/docs/v1/application/run/access-running-containers-locally) · [Modal app list](https://modal.com/docs/cli/latest/app#modal-app-list)
