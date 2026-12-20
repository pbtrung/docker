# mplayer on Northflank

Create a Dockerfile combined service for this repository with **BuildKit**. Set
the Dockerfile path to `/mplayer-nf/Dockerfile` and the build context to
`/mplayer-nf`. The builder fetches the GitHub repository for the local sibling
checkout `../modal` and compiles `mplayer-go/` with CGO and FFmpeg. The runtime
image contains the Go player, browser assets, and cloudflared. It also copies
`mplayer-go/modal/*.py` and `mplayer-go/modal/requirements.txt` into
`/opt/mplayer/modal/`, matching `mplayer-go/mplayer.def`. At startup the Go
player uploads the Python sources to Modal and uses `requirements.txt` to
install dependencies in the remote Modal worker image.

## Build settings

| Setting | Where to set it | Value |
| --- | --- | --- |
| `GITHUB_TOKEN` | Northflank Docker secret mount | Fine-grained GitHub PAT scoped to the Modal repository with **Contents: Read-only** |
| `MODAL_REPO_URL` | Northflank Docker secret mount | GitHub HTTPS clone URL |
| `MODAL_REPO_REF` | Northflank Docker secret mount | Commit SHA, tag or branch |

Set all three values under `dockerSecretMounts` in the Northflank combined
service API, using the names above as mount IDs. BuildKit reads the values
from `/run/secrets` during the checkout. The Git metadata stays in a temporary
mount. Use a commit SHA for `MODAL_REPO_REF` to pin the source. BuildKit's
cache key excludes secret values, so disable build layer caching or trigger
an uncached build when you change a build secret or need to pick up a new
commit from a branch.

## Runtime secrets and tunnel

Link a Northflank runtime secret group to this service and add these required
secrets. Northflank injects them as runtime environment variables.

| Runtime secret | Value |
| --- | --- |
| `MODAL_TOKEN_ID` | Modal token ID |
| `MODAL_TOKEN_SECRET` | Modal token secret |
| `CF_TUNNEL_TOKEN` | Connector token from the remotely managed Cloudflare Tunnel |

Run one replica, since the player takes an exclusive Modal playback lease.
In Cloudflare, set the tunnel's published hostname to an HTTP origin of
`http://127.0.0.1:8000`. The player binds to loopback, so leave Northflank
ports unconfigured. Use Cloudflare Access if the player is private. To check
readiness from inside the container, use a Northflank CMD probe with
`wget -q -O /dev/null http://127.0.0.1:8000/`.

The default command plays the existing Modal `tor` volume. Startup can take
time while the player recovers the volume and acquires the playback lease.

[Northflank combined service API](https://northflank.com/docs/v1/api/project/services/create-combined-service) ·
[Northflank runtime secrets](https://northflank.com/docs/v1/application/secure/manage-secret-groups) ·
[Cloudflare Tunnel tokens](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/)
