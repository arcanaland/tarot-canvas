[private]
default:
  @just --list --list-submodules

mod flatpak 'packaging/mod.just'
mod bench 'bench/mod.just'
mod mac 'packaging/macos/mod.just'

# Build+install+run in the flatpak
[group('dev')]
devel:
  @just flatpak devel

# Build+install+run in the flatpak with a fresh config, data or all
[group('dev')]
devel-fresh WHAT="all":
  @just flatpak devel-fresh {{WHAT}}

# As devel-fresh, but the reference deck is downloaded as on a first launch
[group('dev')]
devel-pristine WHAT="all":
  @just flatpak devel-pristine {{WHAT}}

# Build+install+run in the flatpak in a named profile
[group('dev')]
devel-as NAME:
  @just flatpak devel-as {{NAME}}

# Build+install+run in the flatpak on your release app's library, read-only
[group('dev')]
devel-prod:
  @just flatpak devel-prod

# As devel-prod, but with its settings and other copies taken afresh
[group('dev')]
devel-prod-fresh:
  @just flatpak devel-prod-fresh

# Fetch the reference deck package
[group('dev')]
reference-deck:
  uv run python scripts/fetch_reference_deck.py

[group('dev')]
run: reference-deck
  uv run tarot-canvas

[group('dev')]
test *ARGS: reference-deck
  QT_QPA_PLATFORM=offscreen uv run pytest -n auto {{ARGS}}

# Run the suite under coverage
[group('dev')]
coverage *ARGS: reference-deck
  QT_QPA_PLATFORM=offscreen UV_PROJECT_ENVIRONMENT=.venv-3.14 COVERAGE_FILE=.coverage.suite \
    uv run --python 3.14 pytest -n auto --cov --cov-report= {{ARGS}}
  @just _coverage-report

# Record a session of the real app under coverage
[group('dev')]
coverage-session: reference-deck
  UV_PROJECT_ENVIRONMENT=.venv-3.14 COVERAGE_FILE=.coverage.session \
    uv run --python 3.14 coverage run -m tarot_canvas.main
  @just _coverage-report

[private]
_coverage-report:
  #!/bin/bash
  set -euo pipefail

  export UV_PROJECT_ENVIRONMENT=.venv-3.14
  data=()
  for f in .coverage.suite .coverage.session; do
    [ -f "$f" ] && data+=("$f")
  done
  [ "${#data[@]}" -gt 0 ] || { echo "no coverage data; run just coverage first" >&2; exit 1; }

  uv run --python 3.14 coverage combine --keep "${data[@]}"
  uv run --python 3.14 coverage html --keep-combined
  uv run --python 3.14 coverage json --keep-combined
  uv run --python 3.14 coverage report --keep-combined

[group('dev')]
lint:
  #!/bin/bash
  set -euo pipefail

  uv run ruff check tarot_canvas tests bench scripts packaging
  uv run ruff format --check tarot_canvas tests bench scripts packaging
  uv run lint-imports
  ./scripts/slop-guard.sh

# Refresh one bundled esoterica source from a release, checked against its SHA256SUMS
# e.g. just esoterica-bundle waite waite/v1.0
[group('dev')]
esoterica-bundle SOURCE TAG:
  #!/bin/bash
  set -euo pipefail

  case "{{SOURCE}}" in
    mcelroy)
      files=(
        mcelroy-a-guide-to-tarot-card-meanings-2014.toml
        PROVENANCE.toml
        LicenseRef-McElroy-Uncopyright.txt
      )
      ;;
    waite)
      files=(
        waite-the-pictorial-key-to-the-tarot-1910.toml
        PROVENANCE.toml
      )
      ;;
    *)
      echo "unknown esoterica source: {{SOURCE}} (known: mcelroy, waite)" >&2
      exit 1
      ;;
  esac

  base="https://github.com/arcanaland/esoterica/releases/download/{{TAG}}"
  dest="tarot_canvas/resources/esoterica/{{SOURCE}}"
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT

  for f in "${files[@]}" SHA256SUMS; do
    curl -fsSL -o "$tmp/$f" "$base/$f"
  done

  # Every bundled file must be listed, and match
  for f in "${files[@]}"; do
    sum="$(awk -v f="$f" '$2 == f { print $1 }' "$tmp/SHA256SUMS")"
    [ -n "$sum" ] || { echo "$f is not in SHA256SUMS" >&2; exit 1; }
    (cd "$tmp" && echo "$sum  $f" | sha256sum -c -)
  done

  # Only once every file checked out, so a renamed asset can't linger
  rm -rf "$dest"
  mkdir -p "$dest"
  for f in "${files[@]}"; do
    cp "$tmp/$f" "$dest/"
  done

[group('dev')]
fmt:
  uv run ruff format tarot_canvas tests bench scripts packaging

# The Breeze icons the Mac build carries, re-extracted from this commit
breeze_icons := "7d402d46afbbdbb73cf70be1ec3ee2aee1771279"

[group('dev')]
icons:
  #!/bin/bash
  set -euo pipefail

  checkout=vendor/breeze-icons
  if [ ! -d "$checkout" ]; then
    git clone --filter=blob:none --no-checkout https://invent.kde.org/frameworks/breeze-icons.git "$checkout"
  fi
  git -C "$checkout" fetch --quiet origin
  git -C "$checkout" -c advice.detachedHead=false checkout --quiet {{breeze_icons}}
  uv run python scripts/bundle_breeze_icons.py "$checkout"

# Pin arcana-tarot (latest if VERSION is omitted) and regenerate the Flatpak's modules
[group('dev')]
bump-arcana-tarot VERSION="":
  #!/bin/bash
  set -euo pipefail

  version="{{VERSION}}"
  if [ -z "$version" ]; then
    version=$(curl -fsSL https://pypi.org/pypi/arcana-tarot/json \
      | python3 -c 'import json, sys; print(json.load(sys.stdin)["info"]["version"])')
  fi
  uv add "arcana-tarot==${version}"
  {{just_executable()}} flatpak gen-modules
  echo "arcana-tarot ${version}: now run just test and just flatpak build"

# phase 1: bump the version but don't commit
[group('release')]
release-prepare VERSION="":
  ./scripts/release.sh prepare {{VERSION}}

# phase 2: commit the bump + tag
[group('release')]
release-tag:
  ./scripts/release.sh tag

# phase 3: push the branch and the tag atomically
[group('release')]
release-push:
  ./scripts/release.sh push

# Print the GitHub release page for VERSION (default: this checkout's), with every download row
[group('release')]
release-notes VERSION="":
  #!/bin/bash
  set -euo pipefail

  version="{{VERSION}}"
  [ -n "$version" ] || version="$(uv version --short)"
  uv run --locked python scripts/release_page.py --title "$version"
  echo
  uv run --locked python scripts/release_page.py "$version" --every-download

[group('release')]
release VERSION="":
  #!/bin/bash
  echo "Releasing is three phases:"
  echo
  echo "  just release-prepare {{VERSION}}"
  echo "  <add the <release> entry to tarot_canvas/resources/land.arcana.TarotCanvas.appdata.xml>"
  echo "  just release-tag"
  echo "  just release-push"
  echo
  echo "The notes template is the XML comment at the top of <releases>."
  exit 1
