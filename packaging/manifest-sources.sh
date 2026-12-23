#!/bin/bash
# Print part of a Flatpak manifest's sources: block, which must be its last
#
#   ./manifest-sources.sh --first FILE   the first source (the app's own code)
#   ./manifest-sources.sh --rest FILE    every line after the first source

set -euo pipefail

usage="usage: manifest-sources.sh --first|--rest FILE"
MODE="${1:?${usage}}"
FILE="${2:?${usage}}"

case "${MODE}" in
  --first | --rest) ;;
  *) echo "manifest-sources.sh: ${usage}" >&2; exit 1 ;;
esac

# The first source is its "      - " line and what follows it, blank or deeper,
# up to the next line indented six spaces or less
awk -v mode="${MODE}" '
  $0 == "    sources:" { n++; state = "before"; next }
  state == "before" && /^      - / { state = "first"; found = 1 }
  state == "first" && seen && /[^ ]/ && match($0, /^ */) && RLENGTH <= 6 { state = "rest" }
  state == "first" { seen = 1; if (mode == "--first") print; next }
  state == "rest" && mode == "--rest" { print }
  END {
    if (n != 1 || !found) {
      printf "manifest-sources.sh: expected one \"    sources:\" line and a source under it\n" > "/dev/stderr"
      exit 1
    }
  }
' "${FILE}"
