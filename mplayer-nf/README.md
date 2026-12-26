# mplayer on Northflank

Create a Dockerfile combined service for this repository with **BuildKit**. Set
the Dockerfile path to `/mplayer-nf/Dockerfile` and the build context to
`/mplayer-nf`. The builder fetches the GitHub repository for the local sibling
checkout `../modal` and compiles `mplayer-go/` with CGO and FFmpeg. The
container runs the Go audio producer. The Cloudflare Worker serves the
browser assets and fans out audio to listeners.
The build also copies `mplayer-go/modal/*.py` and
`mplayer-go/modal/requirements.txt` into `/opt/mplayer/modal/`, matching
`mplayer-go/mplayer.def`. At startup the Go player uploads the Python sources to
Modal and uses `requirements.txt` to install dependencies in the remote Modal
worker image.

## Northflank secret group

Restrict both project secret groups to the `mplayer-nf` combined service.
Use a **Runtime** group for the environment variables and a **Build**
group for the three BuildKit Docker secret mounts. Add `CF_INGEST_URL` under
Runtime **Variables** (`secrets.variables`) alongside the credentials. The
entrypoint reads it from the process environment. Keep it as a plain
`wss://` URL whose path is `/ingest`. Add `INGEST_PSK` to the same
Runtime group. Generate a random 32-byte key, store it as 64 hex digits,
and enter the same key in the browser unlock dialog. The Go producer reads
`INGEST_PSK` directly from the runtime environment.

| Secret | Group field | Value |
| --- | --- | --- |
| `MODAL_TOKEN_ID` | `secrets.variables` | Modal token ID |
| `MODAL_TOKEN_SECRET` | `secrets.variables` | Modal token secret |
| `CF_ACCESS_CLIENT_ID` | `secrets.variables` | Client ID of the Cloudflare Access producer service token |
| `CF_ACCESS_CLIENT_SECRET` | `secrets.variables` | Client Secret of the Cloudflare Access producer service token |
| `INGEST_TOKEN` | `secrets.variables` | Same bearer token as the Cloudflare Worker secret |
| `INGEST_PSK` | `secrets.variables` | 64 hex digits for the encrypted audio feed |
| `CF_INGEST_URL` | `secrets.variables` | WebSocket URL such as `wss://radio.example.com/ingest` |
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
Set `MODAL_REPO_REF` to commit `6fd3fd7` or a newer revision of the Modal
repository so the producer reads the runtime key. Deploy the encrypted
Cloudflare Worker and browser assets before starting the updated producer.
Trigger an uncached build after changing a build secret or when picking up a
new commit from a branch.

## Northflank networking

Run one replica because the player takes an exclusive Modal playback lease.
Leave the service's port list empty under **Configure → Networking**. For an
existing service, remove public port 8080 and detach its Northflank custom
domain. Attach the viewer hostname to the Cloudflare Worker and protect it
with Cloudflare Access. Clear the previous Nginx credentials and any obsolete
command or entrypoint override in Northflank.

Go opens an outbound WebSocket to `CF_INGEST_URL` and serves its health probe
at `127.0.0.1:8000` inside the container. Once the producer starts, check the
Northflank logs for `Cloudflare ingest connected`, then open the Worker
hostname in a browser to test playback. [Northflank port settings](https://northflank.com/docs/v1/application/network/configure-ports)

## Northflank health checks

In the `mplayer-nf` service, open **Health checks**, select **Add health check**
for each probe, and choose **CMD**. Both checks reach loopback addresses from
inside the container. Save both checks after deploying the updated image.

| Probe | Initial delay | Interval | Timeout | Max failures |
| --- | --- | --- | --- | --- |
| Liveness | 180 s | 30 s | 3 s | 3 |
| Readiness | 5 s | 10 s | 5 s | 2 |

Use the same command for **Liveness** and **Readiness**. The probe checks the
Go process on loopback. Increase the liveness initial delay if Modal startup
or playback lease recovery regularly takes more than three minutes.

```sh
wget -q -T 2 -O /dev/null http://127.0.0.1:8000/healthz
```

[Northflank health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)

## Default player command

The build copies `magnet.txt` from the root of the Modal repository to
`/opt/mplayer/magnet.txt`. The default command plays the existing Modal `tor`
volume and processes the sources from that list. It publishes 48 kHz stereo
Ogg Opus to the Cloudflare relay.

```sh
mplayer --cf-ingest "$CF_INGEST_URL" --encoder opus /opt/mplayer/magnet.txt
```

Startup can take time while the player recovers the volume and acquires the
playback lease.

[Northflank secret groups](https://northflank.com/docs/v1/application/secure/manage-secret-groups) ·
[Create a secret group](https://northflank.com/docs/v1/api/project/secrets/create-project-secret) ·
[Patch a secret group](https://northflank.com/docs/v1/api/project/secrets/patch-project-secret)
