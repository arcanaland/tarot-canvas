# The macOS app and its disk image. Off a Mac, bundle and check build and try the
# same one-folder app without the .app wrapper; dmg needs a Mac.

version := `sed -n 's/^__version__ = "\(.*\)"/\1/p' ../../tarot_canvas/_version.py`
dmg := 'dist/tarot-canvas-' + version + '-macos-arm64.dmg'

# Build the app with PyInstaller (on a Mac, the signed .app)
bundle:
  #!/bin/bash
  set -euo pipefail

  rm -rf build dist
  mkdir -p build
  if [ "$(uname)" = Darwin ]; then
    iconset=build/TarotCanvas.iconset
    mkdir -p "$iconset"
    for size in 16 32 128 256 512; do
      sips -z $size $size ../../tarot_canvas/resources/icons/icon.png --out "$iconset/icon_${size}x${size}.png" >/dev/null
      sips -z $((size * 2)) $((size * 2)) ../../tarot_canvas/resources/icons/icon.png --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
    done
    iconutil -c icns "$iconset" -o build/TarotCanvas.icns
  fi

  uv run --locked --group mac pyinstaller --noconfirm --clean \
    --distpath dist --workpath build/pyinstaller tarot-canvas.spec

  if [ "$(uname)" = Darwin ]; then
    app=(dist/*.app)
    # Ad hoc: no Developer ID. Notarizing later replaces "-" with one.
    codesign --force --deep --sign - "${app[0]}"
    codesign --verify --deep --strict --verbose=2 "${app[0]}"
  fi

# Import every module and start Qt inside the built app, with a throwaway home
check:
  #!/bin/bash
  set -euo pipefail

  if [ "$(uname)" = Darwin ]; then
    app=(dist/*.app)
    exe=("${app[0]}"/Contents/MacOS/*)
  else
    exe=(dist/tarot-canvas/tarot-canvas)
  fi
  home="$(mktemp -d)"
  trap 'rm -rf "$home"' EXIT
  env -u XDG_DATA_HOME -u XDG_CACHE_HOME -u XDG_CONFIG_HOME HOME="$home" \
    QT_QPA_PLATFORM=offscreen "${exe[0]}" --import-check

# Build, check and package the app as a .dmg with an /Applications link
dmg: bundle check
  #!/bin/bash
  set -euo pipefail

  [ "$(uname)" = Darwin ] || { echo "a .dmg needs hdiutil, which is macOS's" >&2; exit 1; }
  stage=build/dmg
  rm -rf "$stage"
  mkdir -p "$stage"
  app=(dist/*.app)
  ditto "${app[0]}" "$stage/$(basename "${app[0]}")"
  ln -s /Applications "$stage/Applications"
  hdiutil create -volname "$(basename "${app[0]}" .app)" -srcfolder "$stage" -fs HFS+ -format UDZO -ov "{{dmg}}"
  (cd dist && shasum -a 256 "$(basename "{{dmg}}")" >"$(basename "{{dmg}}").sha256")
  echo "{{dmg}}"
