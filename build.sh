#!/bin/bash
# How this bundle was built. Ubuntu 24.04, x86_64.
#   ./build.sh SRC BUILD OUT      SRC = kicad source tree, BUILD = build dir, OUT = where archives go
# Needs the apt packages listed below (installed as root beforehand).
set -euo pipefail
: <<'APT'
apt-get install -y --no-install-recommends build-essential cmake ninja-build pkg-config git swig python3-dev \
  libwxgtk3.2-dev libwxgtk-webview3.2-dev libwxgtk-media3.2-dev libboost-all-dev \
  libocct-data-exchange-dev libocct-draw-dev libocct-foundation-dev libocct-modeling-algorithms-dev \
  libocct-modeling-data-dev libocct-ocaf-dev libocct-visualization-dev libglew-dev libglm-dev \
  libcurl4-openssl-dev libgit2-dev libsecret-1-dev libprotobuf-dev protobuf-compiler libcairo2-dev \
  libharfbuzz-dev libfreetype-dev libglu1-mesa-dev libgl1-mesa-dev libgtk-3-dev libzstd-dev zlib1g-dev \
  libsqlite3-dev unixodbc-dev gettext libxkbcommon-dev libngspice0-dev libnng-dev libspnav-dev \
  libpoppler-dev libpoppler-glib-dev glslang-tools spirv-tools libvulkan-dev patchelf xz-utils
APT
SRC=$(cd "$1" && pwd); BUILD=$2; OUT=$3; V=11.0.0-rc1
mkdir -p "$BUILD" "$OUT"; OUT=$(cd "$OUT" && pwd)
cmake -G Ninja -S "$SRC" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="${PREFIX:-/usr}" \
  -DKICAD_BUILD_QA_TESTS=OFF -DKICAD_BUILD_I18N=OFF -DKICAD_USE_SENTRY=OFF -DKICAD_UPDATE_CHECK=OFF \
  -DKICAD_SPICE_QA=OFF -DKICAD_INSTALL_DEMOS=OFF
ninja -C "$BUILD" -j"$(nproc)" kicad-cli eeschema_kiface pcbnew_kiface gerbview_kiface cvpcb_kiface \
  s3d_plugin_vrml s3d_plugin_oce s3d_plugin_idf bitmap_archive_build

# --- stage, laid out like an AppImage (KiCad looks under $APPDIR/usr when APPDIR is set)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; S=$T/stage; L=$S/usr/lib/x86_64-linux-gnu
mkdir -p "$S/usr/bin" "$L/kicad/plugins/3d" "$S/lib64" "$S/usr/share/kicad/resources" "$S/usr/share/doc/kicad"
one() { find "$BUILD" -name "$1" -type f -print -quit | grep . || { echo "not built: $1" >&2; exit 1; }; }
cp "$(one kicad-cli)" "$(one _eeschema.kiface)" "$(one _pcbnew.kiface)" "$(one _gerbview.kiface)" "$(one _cvpcb.kiface)" "$S/usr/bin/"
for p in vrml oce idf; do cp "$(one "libs3d_plugin_$p.so")" "$L/kicad/plugins/3d/"; done
cp "$(one images.tar.gz)" "$S/usr/share/kicad/resources/"
mkdir "$S/usr/share/kicad/schemas"
cp "$SRC"/api/schemas/*.json "$SRC"/kicad/pcm/schemas/*.json "$SRC"/resources/schemas/*.json "$S/usr/share/kicad/schemas/"
cp "$SRC"/LICENSE* "$S/usr/share/doc/kicad/"
# every shared library they need, KiCad's own and the system's, and the matching loader
mapfile -t objs < <(find "$S" -type f \( -name kicad-cli -o -name '*.kiface' -o -name '*.so' \))
export LD_LIBRARY_PATH; LD_LIBRARY_PATH=$(find "$BUILD" -name '*.so*' -type f -printf '%h\n' | sort -u | paste -sd:)
if ldd "${objs[@]}" | grep 'not found'; then exit 1; fi
ldd "${objs[@]}" | awk '$2=="=>" && $3 ~ /^\// {print $3}' | sort -u | while read -r f; do cp -L --update=none "$f" "$L/"; done
unset LD_LIBRARY_PATH
cp -L /lib64/ld-linux-x86-64.so.2 "$S/lib64/"
find "$S" -type f \( -name kicad-cli -o -name '*.kiface' -o -name '*.so*' \) ! -name 'ld-linux*' | while read -r f; do
  strip --strip-unneeded "$f"; patchelf --remove-rpath "$f"; done
{ echo "KiCad $V, headless (kicad-cli)"; echo "source: $(git -C "$SRC" remote get-url origin) $(git -C "$SRC" rev-parse HEAD)"
  echo "built: $(date -u +%F) on $(. /etc/os-release; echo "$PRETTY_NAME"), $(gcc --version | head -1)"
  echo "wxWidgets $(wx-config --version), glibc $(ldd --version | head -1 | awk '{print $NF}')"; } | tee "$S/BUILD-INFO.txt"
rm -f "$OUT/kicad-$V-runtime.tar.xz"*
tar -C "$S" --sort=name --owner=0 --group=0 -c . | xz -T0 -9e > "$OUT/kicad-$V-runtime.tar.xz"
if [ "$(stat -c %s "$OUT/kicad-$V-runtime.tar.xz")" -gt 95000000 ]; then
  split -b 95M -d "$OUT/kicad-$V-runtime.tar.xz" "$OUT/kicad-$V-runtime.tar.xz.part-"; rm "$OUT/kicad-$V-runtime.tar.xz"; fi
ls -la "$OUT"
