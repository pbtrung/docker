# syntax=docker/dockerfile:1
FROM alpine:edge AS build

RUN apk update && \
    apk --no-cache upgrade && \
    apk --no-cache add build-base ca-certificates ffmpeg-dev git go pkgconf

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
cp -R /checkout/repo/mplayer-go /checkout/repo/magnet.txt /src/
SH

WORKDIR /src/mplayer-go
RUN CGO_ENABLED=1 go build -trimpath -ldflags='-s -w' -o /out/mplayer . && \
    mkdir -p /out/player /out/modal && \
    cp player/player.html player/player.css player/player.js /out/player/ && \
    cp modal/*.py modal/requirements.txt /out/modal/

FROM alpine:edge AS runtime

RUN apk update && \
    apk --no-cache upgrade && \
    apk --no-cache add bash ca-certificates ffmpeg-libs tini && \
    apk --no-cache add --repository https://dl-cdn.alpinelinux.org/alpine/edge/testing cloudflared && \
    addgroup -S mplayer && \
    adduser -S -G mplayer mplayer

WORKDIR /opt/mplayer
COPY --from=build /out/mplayer /usr/local/bin/mplayer
COPY --from=build /out/player ./player
COPY --from=build /out/modal ./modal
COPY --from=build /src/magnet.txt ./magnet.txt
COPY --chmod=755 entrypoint.sh /usr/local/bin/entrypoint.sh

USER mplayer
ENTRYPOINT ["/sbin/tini", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["--player-dir", "/opt/mplayer/player", "--http-host", "0.0.0.0", "--allow-remote-http", "/opt/mplayer/magnet.txt"]
