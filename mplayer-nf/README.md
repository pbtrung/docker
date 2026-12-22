# mplayer on Northflank

Create a Dockerfile combined service for this repository with **BuildKit**. Set
the Dockerfile path to `/mplayer-nf/Dockerfile` and the build context to
`/mplayer-nf`. The builder fetches the GitHub repository for the local sibling
checkout `../modal` and compiles `mplayer-go/` with CGO and FFmpeg. A Node.js 26
build stage installs the browser player's locked dependencies with `npm ci` and
builds the static assets with `npm run build`. The runtime image contains the Go
player, the built browser assets at `/opt/mplayer/player`, and Nginx.
The build also copies `mplayer-go/modal/*.py` and
`mplayer-go/modal/requirements.txt` into `/opt/mplayer/modal/`, matching
`mplayer-go/mplayer.def`. At startup the Go player uploads the Python sources to
Modal and uses `requirements.txt` to install dependencies in the remote Modal
worker image.

## Northflank secret group

Restrict both project secret groups to the `mplayer-nf` combined service.
Use a **Runtime** group for the four environment variables and a **Build**
group for the three BuildKit Docker secret mounts.

| Secret | Group field | Value |
| --- | --- | --- |
| `MODAL_TOKEN_ID` | `secrets.variables` | Modal token ID |
| `MODAL_TOKEN_SECRET` | `secrets.variables` | Modal token secret |
| `NGINX_USER` | `secrets.variables` | HTTP Basic Auth username |
| `NGINX_PASSWORD` | `secrets.variables` | HTTP Basic Auth password (up to 72 bytes) |
| `GITHUB_TOKEN` | `secrets.dockerSecretMounts` | Fine-grained GitHub PAT scoped to the Modal repository with **Contents: Read-only** |
| `MODAL_REPO_URL` | `secrets.dockerSecretMounts` | GitHub HTTPS clone URL |
| `MODAL_REPO_REF` | `secrets.dockerSecretMounts` | Commit SHA, tag or branch |

If the dashboard only shows **Secret Files**, use the project secret group
API to configure the Docker mounts in the Build group. Send the following JSON to
`POST /v1/projects/{projectId}/secrets` for a new group. For an existing group,
use `PATCH /v1/projects/{projectId}/secrets/{secretId}`, omit `name`, and keep
any existing entries you still need in the maps you update. Replace `mplayer-nf` in
`restrictions.nfObjects` if your combined service has a different ID.

```json
{
  "name": "mplayer-nf-build",
  "type": "secret",
  "secretType": "arguments",
  "priority": 10,
  "restrictions": {
    "restricted": true,
    "nfObjects": [{"id": "mplayer-nf", "type": "service"}]
  },
  "secrets": {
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

## Northflank ingress

Run one replica because the player takes an exclusive Modal playback lease.
Set the Nginx port **8080** to **Public HTTP** in Northflank and use its HTTPS
endpoint. The player listens on `127.0.0.1:8000` inside the container. When
migrating an existing deployment, remove `CF_TUNNEL_TOKEN` from the runtime
secret group and update any custom hostname to point to Northflank.

Nginx requires Basic Auth for all player routes. It builds a bcrypt password
file at startup from the runtime secrets and strips the Authorization header
before proxying. Audio streams through without response buffering.

Nginx allows 10 requests per second per client IP with a burst of 50, and 60
requests per second across the service with a burst of 120. Excess requests
receive HTTP 429. Northflank public ingress supplies the client address in
`X-Envoy-External-Address`. The service-wide limit also covers requests made
directly within the project. [Northflank networking](https://northflank.com/docs/v1/application/network/networking-on-northflank)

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
probe passes once the player serves its homepage and Nginx answers its
credential-free `/healthz` endpoint.

```sh
/bin/sh -c 'wget -q -T 2 -O /dev/null http://127.0.0.1:8000/ && wget -q -T 2 -O /dev/null http://127.0.0.1:8080/healthz'
```

[Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)

## Default player command

The build copies `magnet.txt` from the root of the Modal repository to
`/opt/mplayer/magnet.txt`. The default command plays the existing Modal `tor`
volume and processes the sources from that list, serving 44.1 kHz, 16-bit stereo
native FLAC.

```sh
mplayer --encoder flac --player-dir /opt/mplayer/player /opt/mplayer/magnet.txt
```

Startup can take time while the player recovers the volume and acquires the
playback lease.

[Northflank secret groups](https://northflank.com/docs/v1/application/secure/manage-secret-groups) ·
[Create a secret group](https://northflank.com/docs/v1/api/project/secrets/create-project-secret) ·
[Patch a secret group](https://northflank.com/docs/v1/api/project/secrets/patch-project-secret)
