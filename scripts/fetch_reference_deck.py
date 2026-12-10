#!/usr/bin/env python3

import argparse
import hashlib
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "packaging" / "land.arcana.TarotCanvas.yml"
NAME = "rider-waite-smith.tarotdeck"
DEST = REPO / "tarot_canvas" / "resources" / "reference-deck" / NAME

# A source in the tarot-canvas module's list, and its keys
ITEM = "      - "
KEY = "        "


@dataclass(frozen=True)
class Pin:
    url: str
    sha256: str


def sources(manifest: str) -> list[dict[str, str]]:
    # Only what follows `    sources:` counts.
    _, _, block = manifest.partition("\n    sources:\n")
    found: list[dict[str, str]] = []
    for line in block.splitlines():
        if line.startswith(ITEM):
            found.append({})
            entry = line.removeprefix(ITEM)
        elif found and line.startswith(KEY) and not line.startswith(KEY + " "):
            entry = line.removeprefix(KEY)
        else:
            continue
        key, sep, value = entry.partition(": ")
        if sep:
            found[-1][key] = value.strip()
    return found


def pin(manifest: Path) -> Pin:
    matches = [
        s
        for s in sources(manifest.read_text())
        if s.get("type") == "file" and s.get("dest-filename") == NAME
    ]
    if len(matches) != 1:
        sys.exit(
            f"fetch_reference_deck.py: expected one file source named {NAME} in {manifest}, found {len(matches)}"
        )
    match matches[0]:
        case {"url": str(url), "sha256": str(sha256)}:
            return Pin(url, sha256)
        case _:
            sys.exit(
                f"fetch_reference_deck.py: the {NAME} source in {manifest} lacks a url or sha256"
            )


def sha256_of(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(want: Pin, manifest: Path) -> None:
    if DEST.is_file() and sha256_of(DEST) == want.sha256:
        return

    DEST.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=DEST.parent, prefix=f".{NAME}.", suffix=".part", delete=False
    ) as f:
        tmp = Path(f.name)
    try:
        print(f"fetching {want.url}", file=sys.stderr)
        progress = "--progress-bar" if sys.stderr.isatty() else "-sS"
        curl = subprocess.run(["curl", "-fL", progress, "--retry", "3", "-o", tmp, want.url])
        if curl.returncode != 0:
            sys.exit(f"fetch_reference_deck.py: could not download {want.url}")
        got = sha256_of(tmp)
        if got != want.sha256:
            sys.exit(
                f"fetch_reference_deck.py: {want.url} has sha256 {got}, but {manifest} pins {want.sha256}"
            )
        tmp.chmod(0o644)
        tmp.replace(DEST)
    finally:
        tmp.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=MANIFEST, help="The Flatpak manifest")
    args = parser.parse_args()
    fetch(pin(args.manifest), args.manifest)


if __name__ == "__main__":
    main()
