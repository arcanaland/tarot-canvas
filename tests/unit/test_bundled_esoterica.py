import hashlib
import logging
from types import SimpleNamespace

import pytest

from tarot_canvas.models.card_ids import CANONICAL_CARD_IDS
from tarot_canvas.models.deck_types import DeckMetadata, DeckRelation
from tarot_canvas.models.esoterica import RWS, TDM, EsotericaManager
from tarot_canvas.models.esoterica_registry import Role
from tarot_canvas.models.library_curation import set_esoterica_pinned
from tarot_canvas.utils.path_helper import BUNDLED_ESOTERICA_PATH, get_esoterica_directories

MCELROY = "land.arcana/esoterica/mcelroy-a-guide-to-tarot-card-meanings-2014"
MCELROY_FILE = "mcelroy/mcelroy-a-guide-to-tarot-card-meanings-2014.toml"
WAITE = "land.arcana/esoterica/waite-the-pictorial-key-to-the-tarot-1910"
WAITE_FILE = "waite/waite-the-pictorial-key-to-the-tarot-1910.toml"

# Each source's file, as a path under the bundle root
SOURCES = {MCELROY: MCELROY_FILE, WAITE: WAITE_FILE}

# From each release's SHA256SUMS. A new release means updating these by hand.
PINNED_SHA256 = {
    MCELROY_FILE: "5db0519a3d737a97ea4f1ce17e50ab082d340b94d1062d11c29aa1b5fbe5d60c",
    "mcelroy/PROVENANCE.toml": "c1ee15d778ec33b53645367dff0aa0a69450f16842b18bc9a9b8aea0e6ad8195",
    "mcelroy/LicenseRef-McElroy-Uncopyright.txt": (
        "f7f06e183c2ca43fdf4b6ad0036ed37f14cc77410a5f514e4238797cb342279e"
    ),
    WAITE_FILE: "382d8aa423d580da83117ba2ffc380916375f119f991d92c3dcc98fb05d6b59c",
    "waite/PROVENANCE.toml": "ea156eb2d3a532a8f3fc78ae67e5b5cc05433ac83f5891d65ed5da8fde0254b5",
}

SUBDIRECTORIES = sorted({name.split("/", 1)[0] for name in PINNED_SHA256})


def directory_of(identifier):
    return BUNDLED_ESOTERICA_PATH / SOURCES[identifier].split("/", 1)[0]


def listing(directory):
    return sorted(p.name for p in directory.iterdir() if p.name != "__pycache__")


def stub_deck(pattern):
    return SimpleNamespace(
        metadata=DeckMetadata(
            name="Stub", identifier="x/deck/stub", related=(DeckRelation("pattern", pattern),)
        )
    )


@pytest.fixture
def scratch(tmp_path):
    """A first root, so the bundled one is never the root that gets created"""
    return tmp_path / "primary"


@pytest.fixture
def bundled(scratch):
    """The roots of a fresh profile: an empty data directory, then the bundle"""
    return EsotericaManager([scratch, BUNDLED_ESOTERICA_PATH])


@pytest.mark.parametrize("name", sorted(PINNED_SHA256))
def test_each_bundled_file_is_the_released_bytes(name):
    digest = hashlib.sha256((BUNDLED_ESOTERICA_PATH / name).read_bytes()).hexdigest()
    assert digest == PINNED_SHA256[name]


def test_the_bundle_root_holds_only_one_directory_per_source():
    assert listing(BUNDLED_ESOTERICA_PATH) == SUBDIRECTORIES
    assert all((BUNDLED_ESOTERICA_PATH / name).is_dir() for name in SUBDIRECTORIES)


@pytest.mark.parametrize("subdirectory", SUBDIRECTORIES)
def test_each_source_directory_holds_nothing_else(subdirectory):
    expected = sorted(
        name.split("/", 1)[1] for name in PINNED_SHA256 if name.startswith(f"{subdirectory}/")
    )
    assert listing(BUNDLED_ESOTERICA_PATH / subdirectory) == expected


def test_the_bundle_reads_as_its_sources_and_skips_nothing(bundled):
    assert sorted(bundled.sources) == sorted(SOURCES)
    # The PROVENANCE.toml files have no [card], so they are passed over, not listed
    assert bundled.not_read == []


@pytest.mark.parametrize("identifier", sorted(SOURCES))
def test_each_bundled_source_reads_for_every_card(scratch, identifier):
    manager = EsotericaManager([scratch, directory_of(identifier)])

    assert list(manager.sources) == [identifier]
    for card_id in CANONICAL_CARD_IDS:
        assert len(manager.read_card(card_id)) == 1, card_id


def test_some_major_has_a_labelled_symbol(scratch):
    manager = EsotericaManager([scratch, directory_of(MCELROY)])

    labelled = [
        entry
        for card_id in CANONICAL_CARD_IDS
        if card_id.startswith("major_arcana.")
        for reading in manager.read_card(card_id)
        for entry in reading.entries
        if entry.role is Role.SYMBOLS and entry.label
    ]
    assert labelled


@pytest.mark.parametrize("identifier", sorted(SOURCES))
def test_each_bundled_source_is_written_for_the_rider_waite_smith_pattern(bundled, identifier):
    assert bundled.sources[identifier]["pattern"] == RWS


@pytest.mark.parametrize("identifier", sorted(SOURCES))
def test_loading_each_bundled_source_logs_no_warning(scratch, caplog, identifier):
    with caplog.at_level(logging.WARNING):
        EsotericaManager([scratch, directory_of(identifier)])

    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


@pytest.mark.parametrize(
    ("identifier", "name"),
    [
        (MCELROY, "A Guide to Tarot Card Meanings"),
        (WAITE, "The Pictorial Key to the Tarot"),
    ],
)
def test_a_user_copy_with_the_same_identifier_wins(scratch, identifier, name):
    text = (BUNDLED_ESOTERICA_PATH / SOURCES[identifier]).read_text(encoding="utf-8")
    edited = text.replace(f'name = "{name}"', 'name = "My Edited Copy"', 1)
    assert edited != text
    scratch.mkdir(parents=True)
    (scratch / "edited.toml").write_text(edited, encoding="utf-8")

    manager = EsotericaManager([scratch, BUNDLED_ESOTERICA_PATH])

    assert sorted(manager.sources) == sorted(SOURCES)
    assert manager.sources[identifier]["name"] == "My Edited Copy"
    assert manager.sources[identifier]["root"] == scratch
    assert manager.sources[identifier]["included"] is False
    assert manager.shadowed[identifier] == [BUNDLED_ESOTERICA_PATH / SOURCES[identifier]]


def test_the_bundled_source_is_included_and_a_users_is_not(scratch):
    scratch.mkdir(parents=True)
    (scratch / "mine.toml").write_text(
        '[meta]\nidentifier = "me/mine"\n[card."major_arcana.00".passages]\ntext = "Mine."\n',
        encoding="utf-8",
    )

    manager = EsotericaManager([scratch, BUNDLED_ESOTERICA_PATH])

    assert manager.sources[MCELROY]["included"] is True
    assert manager.sources["me/mine"]["included"] is False


def test_mcelroy_comes_before_waite(bundled):
    assert [key for key, _ in bundled.in_order()] == [MCELROY, WAITE]


@pytest.mark.parametrize("pattern", [RWS, TDM])
def test_the_fool_reads_mcelroy_then_waite_on_either_pattern(bundled, pattern):
    readings = bundled.read_card("major_arcana.00", deck=stub_deck(pattern))

    assert [r.name for r in readings] == [
        "A Guide to Tarot Card Meanings",
        "The Pictorial Key to the Tarot",
    ]
    assert "reversed.advice.fortune_telling" in {entry.key for entry in readings[1].entries}


def test_pinning_waite_puts_it_first(bundled):
    set_esoterica_pinned(WAITE, True)

    assert [key for key, _ in bundled.in_order()] == [WAITE, MCELROY]


def test_loading_the_default_roots_writes_nothing_into_the_bundle():
    def stamps():
        return {
            p.relative_to(BUNDLED_ESOTERICA_PATH): p.stat().st_mtime_ns
            for p in BUNDLED_ESOTERICA_PATH.rglob("*")
        }

    before = stamps()

    manager = EsotericaManager()
    manager.reload()

    assert get_esoterica_directories()[0] != BUNDLED_ESOTERICA_PATH
    assert stamps() == before


def test_each_reading_carries_its_sources_identifier(bundled):
    readings = bundled.read_card("major_arcana.00")

    assert [r.identifier for r in readings] == [MCELROY, WAITE]
