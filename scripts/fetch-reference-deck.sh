#!/bin/bash
# Put the reference-deck package the Flatpak manifest pins where a source run finds it
#
#   ./scripts/fetch-reference-deck.sh

set -euo pipefail

[ $# -eq 0 ] || { echo "usage: fetch-reference-deck.sh" >&2; exit 1; }

cd "$(dirname "$0")/.."

fail() {
  echo "fetch-reference-deck.sh: $1" >&2
  exit 1
}

MANIFEST="${REFERENCE_DECK_MANIFEST:-packaging/land.arcana.TarotCanvas.yml}"
NAME="rider-waite-smith.tarotdeck"
DEST="tarot_canvas/resources/reference-deck/${NAME}"

# The url and sha256 of every "      - type: file" source with this dest-filename, one per line
pins=$(awk -v name="${NAME}" '
  function flush() {
    if (type == "file" && filename == name) print url, sha
    type = url = sha = filename = ""
  }
  /^      - / { flush() }
  /^      - type: / { type = $3 }
  /^        url: / { url = $2 }
  /^        sha256: / { sha = $2 }
  /^        dest-filename: / { filename = $2 }
  END { flush() }
' "${MANIFEST}")

count=$(printf '%s' "${pins}" | grep -c . || true)
[ "${count}" -eq 1 ] || fail "expected one file source named ${NAME} in ${MANIFEST}, found ${count}"
read -r url sha256 <<<"${pins}"
[ -n "${url}" ] && [ -n "${sha256}" ] || fail "the ${NAME} source in ${MANIFEST} lacks a url or sha256"

sum() {
  if command -v sha256sum >/dev/null; then
    sha256sum "$1" | cut -d ' ' -f 1
  else
    shasum -a 256 "$1" | cut -d ' ' -f 1
  fi
}

if [ -f "${DEST}" ] && [ "$(sum "${DEST}")" = "${sha256}" ]; then
  exit 0
fi

mkdir -p "$(dirname "${DEST}")"
# In the same directory, so the mv is a rename and the final path is never partial
tmp=$(mktemp "${DEST}.XXXXXX.part")
trap 'rm -f "${tmp}"' EXIT

echo "fetching ${url}" >&2
# A bar on a terminal; in CI, quiet but for errors
progress=(-sS)
[ ! -t 2 ] || progress=(--progress-bar)
curl -fL "${progress[@]}" --retry 3 -o "${tmp}" "${url}" || fail "could not download ${url}"
got=$(sum "${tmp}")
[ "${got}" = "${sha256}" ] || fail "${url} has sha256 ${got}, but ${MANIFEST} pins ${sha256}"
chmod 644 "${tmp}"
mv -f "${tmp}" "${DEST}"
