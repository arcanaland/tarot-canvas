version := `sed -n 's/^__version__ = "\(.*\)"/\1/p' ../../tarot_canvas/_version.py`
dmg := 'dist/tarot-canvas-' + version + '-macos-arm64.dmg'

# Build the app with PyInstaller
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
    # With MAC_SIGN_IDENTITY set, PyInstaller has already signed everything with it
    if [ -z "${MAC_SIGN_IDENTITY:-}" ]; then
      codesign --force --deep --sign - "${app[0]}"
    fi
    codesign --verify --deep --strict --verbose=2 "${app[0]}"
  fi

# See if we can import all the modules and launch main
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

# Package the app on macOS
dmg: bundle check
  #!/bin/bash
  set -euo pipefail

  [ "$(uname)" = Darwin ] || { echo "only runs on macOS" >&2; exit 1; }

  stage=build/dmg
  rm -rf "$stage"
  mkdir -p "$stage"
  app=(dist/*.app)
  ditto "${app[0]}" "$stage/$(basename "${app[0]}")"

  ln -s /Applications "$stage/Applications"

  hdiutil create -volname "$(basename "${app[0]}" .app)" -srcfolder "$stage" -fs HFS+ -format UDZO -ov "{{dmg}}"

  if [ -n "${MAC_SIGN_IDENTITY:-}" ]; then
    codesign --sign "$MAC_SIGN_IDENTITY" --timestamp "{{dmg}}"

    # Notarize with a keychain profile here, or with an App Store Connect API key in CI
    if [ -n "${MAC_NOTARY_PROFILE:-}" ]; then
      auth=(--keychain-profile "$MAC_NOTARY_PROFILE")
    elif [ -n "${MAC_NOTARY_KEY:-}" ]; then
      auth=(--key "$MAC_NOTARY_KEY" --key-id "$MAC_NOTARY_KEY_ID" --issuer "$MAC_NOTARY_ISSUER")
    else
      echo "signed but not notarized: set MAC_NOTARY_PROFILE or MAC_NOTARY_KEY" >&2
      exit 1
    fi
    xcrun notarytool submit "{{dmg}}" "${auth[@]}" --wait --timeout 30m --output-format json \
      | tee build/notary.json || true
    if ! grep -q '"status" *: *"Accepted"' build/notary.json; then
      id=$(sed -n 's/.*"id" *: *"\([^"]*\)".*/\1/p' build/notary.json)
      if grep -q '"status" *: *"Invalid"' build/notary.json; then
        xcrun notarytool log "$id" "${auth[@]}" >&2
      elif [ -n "$id" ]; then
        # Apple is still working on it: the signed image is unchanged, so don't rebuild it
        echo "still in progress: xcrun notarytool wait $id ..., then xcrun stapler staple {{dmg}}" >&2
      fi
      exit 1
    fi
    # The ticket goes in the image, so Gatekeeper needn't ask Apple at first launch
    xcrun stapler staple "{{dmg}}"
    spctl --assess --type open --context context:primary-signature --verbose=2 "{{dmg}}"
  fi

  (cd dist && shasum -a 256 "$(basename "{{dmg}}")" >"$(basename "{{dmg}}").sha256")
  echo "{{dmg}}"
