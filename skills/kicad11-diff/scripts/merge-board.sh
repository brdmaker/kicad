#!/bin/sh
# Three-way merge of a KiCad board by item (footprint, track, zone, ...) instead of by text line.
#
#   merge-board.sh ANCESTOR OURS THEIRS [OUT]     OUT defaults to OURS
#   merge-board.sh --install [REPO]               use it for .kicad_pcb in `git merge` and `git rebase` in this clone
#
# Exit 0: merged. Exit 1: both sides changed the same item; OUT holds the merge with OUR version of those items.
# KiCad 11 writes its own format; when OURS was a KiCad 10 (or older) board, the result is converted to KiCad 10.
# Boards only: a schematic sheet cannot be merged by KiCad without the other sheets beside it.
set -eu
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
CLI="$HERE/../../kicad11-cli/scripts/kicad-cli"
if [ "${1:-}" = --install ]; then
    R="$(git -C "${2:-.}" rev-parse --show-toplevel)"
    git -C "$R" config merge.kicad11-pcb.name "KiCad 11 item merge for boards"
    git -C "$R" config merge.kicad11-pcb.driver "sh '$HERE/merge-board.sh' %O %A %B"
    A="$(git -C "$R" rev-parse --git-path info/attributes)"
    case "$A" in /*) ;; *) A="$R/$A" ;; esac
    mkdir -p "$(dirname "$A")"; touch "$A"
    l="*.kicad_pcb merge=kicad11-pcb"; grep -qxF "$l" "$A" || echo "$l" >> "$A"
    echo "installed in $R (.git/config and .git/info/attributes; nothing to commit)"; exit 0
fi
[ $# -ge 3 ] || { sed -n '2,9p' "$0"; exit 2; }
OUT="${4:-$2}"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
i=0; for f in "$1" "$2" "$3"; do i=$((i + 1)); cp "$f" "$T/$i.kicad_pcb"; done
V="$(head -c 2000 "$2" | grep -oE '\(version [0-9]+' | head -1 | tr -dc 0-9)"
rc=0; sh "$CLI" git-mergedriver --kind pcb -o "$T/m.kicad_pcb" "$T/1.kicad_pcb" "$T/2.kicad_pcb" "$T/3.kicad_pcb" > "$T/log" 2>&1 || rc=$?
{ [ "$rc" -eq 0 ] || [ "$rc" -eq 5 ]; } && [ -s "$T/m.kicad_pcb" ] || { cat "$T/log" >&2; echo "error: KiCad could not merge" >&2; exit 2; }
if [ "${V:-0}" -le 20260306 ]; then
    sh "$CLI" pcb downgrade --target 10.0 -o "$T/d.kicad_pcb" "$T/m.kicad_pcb" > "$T/dlog" 2>&1 && [ -s "$T/d.kicad_pcb" ] || {
        cat "$T/dlog" >&2; echo "error: the merge does not convert back to KiCad 10" >&2; exit 2; }
    mv "$T/d.kicad_pcb" "$T/m.kicad_pcb"
fi
cat "$T/m.kicad_pcb" > "$OUT"
[ "$rc" -eq 0 ] || { grep -i conflict "$T/log" | sed 's/ in \/.*//' >&2; echo "kept OUR version of the items both sides changed; check them" >&2; exit 1; }
