#!/bin/sh
# Install headless KiCad 11 and the Python package its API client needs. Safe to run again.
#
# Usage: setup.sh [-f]          -f installs again even when it is already there
#
# Goes to $KICAD11_HOME (default ~/.cache/kicad11-skill): kicad/kicad-cli and python/. Fetches the branch named
# in ../binaries.pins from github.com (160 MB) and checks commit and hashes before running anything from it.
# Needs Linux x86_64 and git tar xz sha256sum bash python3 with pip; nothing from apt.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
PINS="$HERE/../binaries.pins"
H="${KICAD11_HOME:-${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/kicad11-skill}"
FORCE=0; [ "${1:-}" != "-f" ] || FORCE=1
pin() { awk -v k="$1" '$1 == k {print $2}' "$PINS"; }
[ "$(uname -s)-$(uname -m)" = Linux-x86_64 ] || { echo "error: the build is for Linux x86_64 only" >&2; exit 1; }
mkdir -p "$H"

if [ "$FORCE" -eq 1 ] || [ ! -f "$H/kicad/.commit" ] || [ "$(cat "$H/kicad/.commit")" != "$(pin commit)" ]; then
    T="$(mktemp -d "$H/tmp.XXXXXX")"; trap 'rm -rf "$T"' EXIT
    echo "Fetching KiCad 11 ($(pin branch)) ..." >&2
    git clone -q --depth 1 --branch "$(pin branch)" "${KICAD11_REPO:-https://github.com/brdmaker/kicad}" "$T/src" || {
        echo "NETWORK_BLOCKED host=github.com (or the branch is gone)" >&2; exit 1; }
    have="$(git -C "$T/src" rev-parse HEAD)"
    [ "$have" = "$(pin commit)" ] || { echo "error: the branch is at $have, not the pinned commit $(pin commit); review it and update binaries.pins" >&2; exit 1; }
    printf '%s  %s\n%s  %s\n' "$(pin sums)" "$T/src/SHA256SUMS" "$(pin script_install)" "$T/src/install.sh" | sha256sum --quiet -c -
    bash "$T/src/install.sh" "$T/kicad" >&2                    # checks the archives against SHA256SUMS first
    echo "$have" > "$T/kicad/.commit"
    rm -rf "$H/kicad"; mv "$T/kicad" "$H/kicad"
fi
if ! PYTHONPATH="$H/python" python3 -c "import google.protobuf" 2>/dev/null; then
    python3 -m pip install -q --disable-pip-version-check --root-user-action=ignore --target "$H/python" protobuf >&2
fi
echo "KiCad $("$H/kicad/kicad-cli" version) at $H/kicad/kicad-cli" >&2
echo "$H/kicad/kicad-cli"
