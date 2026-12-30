#!/bin/sh
# Build this machine's Linux release inside Debian 12, so the executables run
# on glibc 2.34 or newer (Debian 12, Ubuntu 22.04 and later). Uses podman or
# docker; set CONTAINER_ENGINE to choose. Run from the repository root.
set -eu
engine=${CONTAINER_ENGINE:-$(command -v podman || command -v docker || true)}
if [ -z "$engine" ]; then
    echo "Install podman or docker, or set CONTAINER_ENGINE." >&2
    exit 1
fi
owner=""
case "$(basename "$engine")" in
    docker*) owner="$(id -u):$(id -g)" ;;
esac
"$engine" run --rm -e OWNER="$owner" -v "$(pwd)":/src:Z -w /src debian:bookworm-slim sh -euc '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends python3 curl git ca-certificates clang-16 libc6-dev binutils >/dev/null
    ln -sf /usr/bin/clang-16 /usr/local/bin/clang
    eval "$(python3 scripts/install-blood.py)"
    export BLOOD BLOOD_ROOT
    status=0
    python3 scripts/release.py || status=$?
    if [ -n "$OWNER" ]; then chown -R "$OWNER" release terminal macos 2>/dev/null || true; fi
    exit $status
'
