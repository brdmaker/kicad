#!/bin/bash
# Install the headless KiCad 11.0.0-rc1 bundle from this branch.
#   ./install.sh [PREFIX]        default PREFIX=/opt/kicad-11.0.0-rc1
# Checks the archives against SHA256SUMS, unpacks kicad-cli with its libraries and glibc, the symbol, footprint
# and template libraries, and writes PREFIX/kicad-cli. Needs bash, tar, xz, sha256sum on x86-64 Linux.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); . "$here/lib.sh"
P=${1:-/opt/kicad-11.0.0-rc1}
(cd "$here" && sha256sum --quiet -c SHA256SUMS)
mkdir -p "$P"
# from the 10.0.8 data only the libraries; KiCad's own resources come with the runtime
unpack "$here/kicad-10.0.8-data.tar.xz" "$P" --wildcards '*usr/share/kicad/symbols*' '*usr/share/kicad/footprints*' '*usr/share/kicad/template*'
unpack "$here/kicad-11.0.0-rc1-runtime.tar.xz" "$P"
mkdir -p "$P/usr/share/kicad/3dmodels" "$P/config/11.0"
for t in sym-lib-table fp-lib-table; do [ -e "$P/config/11.0/$t" ] || cp "$P/usr/share/kicad/template/$t" "$P/config/11.0/"; done
install -m 755 "$here/kicad-cli" "$P/kicad-cli"
echo "installed: $P/kicad-cli ($("$P/kicad-cli" version))"
