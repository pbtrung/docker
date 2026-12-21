# mplayer on Northflank

Create a Dockerfile combined service for this repository with **BuildKit**. Set
the Dockerfile path to `/mplayer-nf/Dockerfile` and the build context to
`/mplayer-nf`. The builder fetches the GitHub repository for the local sibling
checkout `../modal` and compiles `mplayer-go/` with CGO and FFmpeg. A Node.js 26
build stage installs the browser player's locked dependencies with `npm ci` and
builds the static assets with `npm run build`. The runtime image contains the Go
player, the built browser assets at `/opt/mplayer/player`, and cloudflared.
The build also copies `mplayer-go/modal/*.py` and
`mplayer-go/modal/requirements.txt` into `/opt/mplayer/modal/`, matching
`mplayer-go/mplayer.def`. At startup the Go player uploads the Python sources to
Modal and uses `requirements.txt` to install dependencies in the remote Modal
worker image.

## Northflank secret group

Create one **Build & Runtime** project secret group and restrict it to the
`mplayer-nf` combined service. Add all six values to that group. The group
provides the runtime environment variables and the Docker secret mounts for
BuildKit. Northflank also makes the group's variables available to the build
as build arguments. This Dockerfile does not declare or read those arguments.

| Secret | Group field | Value |
| --- | --- | --- |
| `MODAL_TOKEN_ID` | `secrets.variables` | Modal token ID |
| `MODAL_TOKEN_SECRET` | `secrets.variables` | Modal token secret |
| `CF_TUNNEL_TOKEN` | `secrets.variables` | Connector token from the remotely managed Cloudflare Tunnel |
| `GITHUB_TOKEN` | `secrets.dockerSecretMounts` | Fine-grained GitHub PAT scoped to the Modal repository with **Contents: Read-only** |
| `MODAL_REPO_URL` | `secrets.dockerSecretMounts` | GitHub HTTPS clone URL |
| `MODAL_REPO_REF` | `secrets.dockerSecretMounts` | Commit SHA, tag or branch |

If the dashboard only shows **Secret Files**, use the project secret group
API to configure the Docker mounts. Send the following JSON to
`POST /v1/projects/{projectId}/secrets` for a new group. For an existing group,
use `PATCH /v1/projects/{projectId}/secrets/{secretId}`, omit `name`, and keep
any existing entries you still need in the maps you update. Replace `mplayer-nf` in
`restrictions.nfObjects` if your combined service has a different ID.

```json
{
  "name": "mplayer-nf",
  "type": "secret",
  "secretType": "environment-arguments",
  "restrictions": {
    "restricted": true,
    "nfObjects": [{"id": "mplayer-nf", "type": "service"}]
  },
  "secrets": {
    "variables": {
      "MODAL_TOKEN_ID": "<Modal token ID>",
      "MODAL_TOKEN_SECRET": "<Modal token secret>",
      "CF_TUNNEL_TOKEN": "<Cloudflare Tunnel token>"
    },
    "dockerSecretMounts": {
      "GITHUB_TOKEN": {"data": "<base64 of the PAT>", "encoding": "utf-8"},
      "MODAL_REPO_URL": {"data": "<base64 of the HTTPS clone URL>", "encoding": "utf-8"},
      "MODAL_REPO_REF": {"data": "<base64 of the commit SHA, tag, or branch>", "encoding": "utf-8"}
    }
  }
}
```

BuildKit reads the three Docker mounts from `/run/secrets` during checkout.
Use commit `3310460` or a later revision of the Modal repository that supports
`--encoder flac`. Trigger an uncached build after changing a build secret or when
picking up a new commit from a branch.

## Cloudflare Tunnel

Run one replica, since the player takes an exclusive Modal playback lease.
In Cloudflare, set the tunnel's published hostname to an HTTP origin of
`http://127.0.0.1:8000`. The player listens on that loopback address. Leave Northflank
ports unconfigured when Cloudflare Tunnel provides access. Use Cloudflare
Access if the player is private.

## Northflank health checks

In the `mplayer-nf` service, open **Health checks**, select **Add health check**
for each probe, and choose **CMD**. Both checks reach loopback addresses from
inside the container. Save both checks after deploying the updated image.

| Probe | Initial delay | Interval | Timeout | Max failures |
| --- | --- | --- | --- | --- |
| Liveness | 180 s | 30 s | 3 s | 3 |
| Readiness | 5 s | 10 s | 5 s | 2 |

Enter this command for **Liveness**. Repeated failures restart the container
when the player cannot serve its homepage. Increase the initial delay if Modal
startup or playback lease recovery regularly takes more than three minutes.

```sh
wget -q -T 2 -O /dev/null http://127.0.0.1:8000/
```

Enter this command for **Readiness** and keep the success threshold at 1. The
probe passes once the player serves its homepage and cloudflared has an active
Cloudflare connection. Northflank reports readiness while Cloudflare manages
traffic to the tunnel independently.

```sh
/bin/sh -c 'wget -q -T 2 -O /dev/null http://127.0.0.1:8000/ && wget -q -T 2 -O /dev/null http://127.0.0.1:20241/ready'
```

[Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks) · [Cloudflare Tunnel readiness](https://developers.cloudflare.com/tunnel/observability/)

## Default player command

The build copies `magnet.txt` from the root of the Modal repository to
`/opt/mplayer/magnet.txt`. The default command plays the existing Modal `tor`
volume and processes the sources from that list, serving 44.1 kHz, 16-bit stereo
Ogg FLAC.

```sh
mplayer --encoder flac --player-dir /opt/mplayer/player /opt/mplayer/magnet.txt
```

Startup can take time while the player recovers the volume and acquires the
playback lease.

[Northflank secret groups](https://northflank.com/docs/v1/application/secure/manage-secret-groups) ·
[Create a secret group](https://northflank.com/docs/v1/api/project/secrets/create-project-secret) ·
[Patch a secret group](https://northflank.com/docs/v1/api/project/secrets/patch-project-secret) ·
[Cloudflare Tunnel tokens](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/)
