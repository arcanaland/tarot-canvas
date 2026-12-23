#!/bin/bash
# Print the manifest submit gives Flathub: the tag's body, Flathub's first source
# unchanged (the release archive and its x-checker-data), then every source after
# the tag's first
#
#   ./splice-sources.sh FLATHUB TAGGED

set -euo pipefail

usage="usage: splice-sources.sh FLATHUB TAGGED"
FLATHUB="${1:?${usage}}"
TAGGED="${2:?${usage}}"

HERE="$(dirname "$0")"

fail() {
  echo "splice-sources.sh: $1" >&2
  exit 1
}

# Each part straight to stdout: a command substitution would drop the body's trailing blank line
"${HERE}"/manifest-body.sh "${TAGGED}" || fail "no body in ${TAGGED}"
echo "    sources:"
"${HERE}"/manifest-sources.sh --first "${FLATHUB}" || fail "no first source in ${FLATHUB}"
"${HERE}"/manifest-sources.sh --rest "${TAGGED}" || fail "no sources in ${TAGGED}"
