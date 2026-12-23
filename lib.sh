# unpack ARCHIVE DEST [TAR ARGS] : ARCHIVE is the .tar.xz name, stored whole or split into .part-NN files
unpack() {
  local a=$1 d=$2; shift 2
  if [ -e "$a" ]; then xz -dc "$a" | tar -x -C "$d" "$@"
  elif ls "$a".part-* >/dev/null 2>&1; then cat "$a".part-* | xz -dc | tar -x -C "$d" "$@"
  else echo "missing archive: $a" >&2; return 1; fi
}
