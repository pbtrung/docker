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

Enable **Northflank CDN** for the linked custom subdomain and wait until it
is active. Under **Configure → Networking → Custom domains & security rules**
for port 8080, disable the default `code.run` hostname. [Northflank CDN](https://northflank.com/docs/v1/application/domains/use-a-cdn) · [Domain routing](https://northflank.com/docs/v1/application/domains/link-a-domain-to-a-port)

Nginx checks `X-Envoy-External-Address` against Fastly's IPv4 and IPv6 ranges
and returns HTTP 403 before Basic Auth when the address is outside those ranges.
Northflank guarantees this header only on public ingress. Internal and VPC
requests can supply their own value, and Fastly IPs are shared among customers.
Keep Basic Auth on every player route. Audio streams without response buffering,
and Nginx marks player responses `private, no-store` for the CDN. [Northflank networking](https://northflank.com/docs/v1/application/network/networking-on-northflank)

The image build fetches the official Fastly IP list and fails if it cannot
download the list or validate its shape. Run an uncached build whenever Fastly
announces a range change. [Fastly public IP list](https://www.fastly.com/documentation/reference/api/utils/public-ip-list/)

Nginx limits each connecting Fastly IP to 10 requests per second with a burst of
50, and the service to 60 requests per second with a burst of 120. Excess
requests receive HTTP 429. Viewers sharing a Fastly egress IP share its
request-rate limit. Nginx also caps concurrent player requests at 50 across
the service. The Go player caps audio listeners at 20, leaving room for
metadata and stop requests.

The proxy accepts GET and HEAD for playback routes and POST for
`/stream/stop`. Request bodies are capped at 1 KiB. Nginx allows 120 seconds
between upstream reads so active audio streams can stay open.

After deployment, requesting `/` on the CDN hostname without credentials
should return HTTP 401. The same request on a direct public Northflank route,
if one is still enabled, should return HTTP 403. Nginx only accepts
`/healthz` from `127.0.0.1`. The CMD readiness probe reaches it directly
inside the container.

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
