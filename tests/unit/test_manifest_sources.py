"""The scripts that carry the manifest's sources to Flathub, and find the pinned deck in it."""

import subprocess
from pathlib import Path

import pytest

import tarot_canvas

ROOT = Path(tarot_canvas.__file__).parent.parent
PACKAGING = ROOT / "packaging"
FETCH = ROOT / "scripts" / "fetch-reference-deck.sh"

BODY = """\
app-id: land.arcana.TarotCanvas
modules:
  - name: tarot-canvas
    build-commands:
      - bash packaging/flatpak-build.sh

"""

FLATHUB = (
    BODY
    + """\
    sources:
      - type: archive
        url: https://example.org/tarot-canvas-1.0.0.tar.gz
        sha256: aaaa

        x-checker-data:
          type: json
          is-main-source: true
"""
)

DECK_SOURCE = """\
      # Moves by hand
      - type: file
        url: https://example.org/deck-2.0.tarotdeck
        sha256: bbbb
        dest: tarot_canvas/resources/reference-deck
        dest-filename: rider-waite-smith.tarotdeck
"""

TAGGED = (
    BODY.replace("build-commands", "build-options:\n      env: []\n    build-commands")
    + """\
    sources:
      - type: dir
        path: ..
"""
    + DECK_SOURCE
)


def run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", *map(str, args)], capture_output=True, text=True, check=False)


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def test_rest_is_everything_after_the_first_source(tmp_path: Path) -> None:
    tagged = write(tmp_path, "tagged.yml", TAGGED)
    flathub = write(tmp_path, "flathub.yml", FLATHUB)

    assert run(PACKAGING / "manifest-sources.sh", "--rest", tagged).stdout == DECK_SOURCE
    assert run(PACKAGING / "manifest-sources.sh", "--rest", flathub).stdout == ""


def test_first_keeps_a_blank_line_inside_the_source(tmp_path: Path) -> None:
    flathub = write(tmp_path, "flathub.yml", FLATHUB)

    first = run(PACKAGING / "manifest-sources.sh", "--first", flathub).stdout

    assert first == FLATHUB.split("    sources:\n")[1]


def test_splice_keeps_flathubs_archive_and_carries_the_tags_other_sources(
    tmp_path: Path,
) -> None:
    flathub = write(tmp_path, "flathub.yml", FLATHUB)
    tagged = write(tmp_path, "tagged.yml", TAGGED)

    result = run(PACKAGING / "splice-sources.sh", flathub, tagged)

    assert result.returncode == 0, result.stderr
    tagged_body = TAGGED.split("    sources:\n")[0]
    flathub_archive = FLATHUB.split("    sources:\n")[1]
    assert result.stdout == tagged_body + "    sources:\n" + flathub_archive + DECK_SOURCE


def test_splice_fails_on_a_manifest_without_sources(tmp_path: Path) -> None:
    flathub = write(tmp_path, "flathub.yml", BODY)
    tagged = write(tmp_path, "tagged.yml", TAGGED)

    result = run(PACKAGING / "splice-sources.sh", flathub, tagged)

    assert result.returncode != 0
    assert "splice-sources.sh" in result.stderr


@pytest.mark.parametrize(("copies", "found"), [(0, 0), (2, 2)])
def test_fetch_wants_exactly_one_pinned_deck(tmp_path: Path, copies: int, found: int) -> None:
    manifest = write(
        tmp_path,
        "manifest.yml",
        TAGGED.replace(DECK_SOURCE, DECK_SOURCE * copies),
    )

    result = subprocess.run(
        ["bash", str(FETCH)],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "REFERENCE_DECK_MANIFEST": str(manifest)},
    )

    assert result.returncode != 0
    assert f"found {found}" in result.stderr
