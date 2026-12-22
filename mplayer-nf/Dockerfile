# syntax=docker/dockerfile:1
FROM alpine:edge AS source

RUN apk update && \
    apk --no-cache upgrade && \
    apk --no-cache add ca-certificates git

WORKDIR /src

RUN --mount=type=secret,id=GITHUB_TOKEN,required=true \
    --mount=type=secret,id=MODAL_REPO_URL,required=true \
    --mount=type=secret,id=MODAL_REPO_REF,required=true \
    --mount=type=tmpfs,target=/checkout <<'SH'
set -eu
repo_url=$(cat /run/secrets/MODAL_REPO_URL)
repo_ref=$(cat /run/secrets/MODAL_REPO_REF)
case "$repo_url" in
    https://github.com/*) ;;
    *) echo 'MODAL_REPO_URL must be a GitHub HTTPS URL' >&2; exit 1 ;;
esac
: "${repo_ref:?MODAL_REPO_REF must not be empty}"
if [ ! -s /run/secrets/GITHUB_TOKEN ]; then
    echo 'GITHUB_TOKEN must not be empty' >&2
    exit 1
fi
# Git parses raw revisions before it learns the remote's object format.
case "$repo_ref" in
    *[!0-9a-fA-F]*) ;;
    *) if [ "${#repo_ref}" -eq 64 ]; then export GIT_DEFAULT_HASH=sha256; fi ;;
esac
# Scope the helper to GitHub and keep the token out of the URL and Git config.
if ! GIT_TERMINAL_PROMPT=0 git \
    -c credential.helper= \
    -c 'credential.https://github.com.helper=!f() {
        if [ "$1" = get ]; then
            printf "username=x-access-token\npassword=%s\n\n" "$(cat /run/secrets/GITHUB_TOKEN)"
        fi
    }; f' \
    -c http.followRedirects=false \
    clone --quiet --no-checkout --depth=1 --revision="$repo_ref" -- "$repo_url" /checkout/repo \
    2>/dev/null; then
    echo 'Unable to clone the Modal repository. Check GITHUB_TOKEN, MODAL_REPO_URL and MODAL_REPO_REF.' >&2
    exit 1
fi
git -C /checkout/repo checkout --quiet HEAD -- mplayer-go magnet.txt
git -C /checkout/repo rev-parse HEAD > /src/mplayer-revision
cp -R /checkout/repo/mplayer-go /checkout/repo/magnet.txt /src/
SH

FROM source AS build

RUN apk --no-cache add build-base ffmpeg-dev go pkgconf

WORKDIR /src/mplayer-go
RUN CGO_ENABLED=1 go build -trimpath \
    -ldflags="-s -w -X main.buildRevision=$(cat /src/mplayer-revision)" -o /out/mplayer . && \
    mkdir -p /out/modal && \
    cp modal/*.py modal/requirements.txt /out/modal/

FROM node:26-alpine AS player-build

WORKDIR /src/player
COPY --from=source /src/mplayer-go/player/package.json /src/mplayer-go/player/package-lock.json ./
RUN npm ci --include=dev
COPY --from=source /src/mplayer-go/player/ ./
RUN npm run build

FROM alpine:edge AS fastly-ips
RUN apk --no-cache add ca-certificates curl jq
RUN <<'SH'
set -eu
curl -fsSL --proto '=https' --retry 3 --connect-timeout 10 --max-time 30 \
    -o /tmp/fastly.json https://api.fastly.com/public-ip-list
jq -er '
    if ((.addresses | type) == "array" and (.ipv6_addresses | type) == "array"
        and (.addresses | length) > 0 and (.ipv6_addresses | length) > 0)
    then (.addresses + .ipv6_addresses)
    else error("Fastly response must contain both IPv4 and IPv6 ranges")
    end
    | if all(.[]; type == "string" and test("^[0-9A-Fa-f:.]+/[1-9][0-9]{0,2}$"))
      then unique[] | "\(.) 1;"
      else error("Fastly response contains an invalid CIDR")
      end
' /tmp/fastly.json > /fastly-ips.conf
SH

FROM alpine:edge AS runtime

RUN apk update && \
    apk --no-cache upgrade && \
    apk --no-cache add apache2-utils bash ca-certificates ffmpeg-libs nginx tini && \
    addgroup -S mplayer && \
    adduser -S -G mplayer mplayer && \
    install -d -m 0700 -o mplayer -g mplayer /run/mplayer-nginx

RUN printf 'mplayer\n' > /etc/hostname && \
    printf "%s\n" "PS1='mplayer> '" > /etc/profile.d/mplayer-prompt.sh

ENV PS1="mplayer> "

WORKDIR /opt/mplayer
COPY --from=build /out/mplayer /usr/local/bin/mplayer
COPY --from=player-build /src/player/dist ./player
COPY --from=build /out/modal ./modal
COPY --from=source /src/magnet.txt ./magnet.txt
COPY --chmod=755 entrypoint.sh /usr/local/bin/entrypoint.sh

COPY --from=fastly-ips /fastly-ips.conf /etc/nginx/fastly-ips.conf
COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 8080
USER mplayer
ENTRYPOINT ["/sbin/tini", "-s", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["--encoder", "flac", "--player-dir", "/opt/mplayer/player", "/opt/mplayer/magnet.txt"]
