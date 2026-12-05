import os
import tomllib
from types import SimpleNamespace

import pytest

from tarot_canvas.models import deck_installs
from tarot_canvas.models.deck_installs import InstallRecord
from tarot_canvas.models.deck_types import DeckMetadata
from tests.unit.test_library_model import catalog_entry

MARSEILLE_ID = "land.arcana/deck/cbd-marseille"
SHA = "ab" * 32


def deck(path, identifier=MARSEILLE_ID, version="1.0"):
    return SimpleNamespace(
        metadata=DeckMetadata(name="A deck", identifier=identifier, version=version),
        root_path=str(path),
    )


def marseille(version="1.1", **overrides):
    return catalog_entry("marseille", identifier=MARSEILLE_ID, version=version, **overrides)


def stored(file):
    return tomllib.loads(file.read_text()) if file.exists() else {}


# --- the record ------------------------------------------------------------------


def test_a_record_round_trips(installs_file, decks_root):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)

    assert deck_installs.installed(deck(decks_root / "cbd-marseille")) == InstallRecord(
        MARSEILLE_ID, "1.0", SHA
    )
    assert stored(installs_file) == {
        "decks": {"cbd-marseille": {"identifier": MARSEILLE_ID, "version": "1.0", "sha256": SHA}}
    }


def test_a_deck_without_a_record_has_none(decks_root):
    assert deck_installs.installed(deck(decks_root / "cbd-marseille")) is None


def test_a_record_naming_another_identifier_is_not_believed_and_is_left_alone(
    installs_file, decks_root
):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)
    before = installs_file.read_bytes()

    mine = deck(decks_root / "cbd-marseille", identifier="org.example/deck/mine")
    assert deck_installs.installed(mine) is None
    assert installs_file.read_bytes() == before


def test_a_deck_outside_the_primary_root_has_no_record(tmp_path, decks_root):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)

    assert deck_installs.installed(deck(tmp_path / "external" / "cbd-marseille")) is None


def test_an_unreadable_file_reads_as_empty_and_is_never_overwritten(installs_file, decks_root):
    installs_file.write_bytes(b"[decks\nnot toml")

    assert deck_installs.installed(deck(decks_root / "cbd-marseille")) is None
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)
    deck_installs.forget(decks_root / "cbd-marseille")
    deck_installs.adopt([marseille()], [deck(decks_root / "cbd-marseille")])

    assert installs_file.read_bytes() == b"[decks\nnot toml"


def test_forgetting_drops_only_that_record(installs_file, decks_root):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)
    deck_installs.record("aquatic-tarot", "land.arcana/deck/aquatic-tarot", "2.0", SHA)

    deck_installs.forget(decks_root / "cbd-marseille")

    assert list(stored(installs_file)["decks"]) == ["aquatic-tarot"]


def test_forgetting_the_last_record_empties_the_file(installs_file, decks_root):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)
    deck_installs.forget(decks_root / "cbd-marseille")

    assert stored(installs_file) == {}


def test_forgetting_an_unrecorded_folder_writes_nothing(installs_file, decks_root):
    deck_installs.forget(decks_root / "mine")

    assert not installs_file.exists()


# --- adoption --------------------------------------------------------------------


def adopted(installs_file):
    return stored(installs_file).get("decks", {})


@pytest.mark.parametrize("installed_version", ["1.1", "1.0", "0.9"])
def test_a_deck_no_newer_than_the_index_is_adopted_at_its_own_version(
    installs_file, decks_root, installed_version
):
    assert deck_installs.adopt(
        [marseille("1.1")], [deck(decks_root / "cbd-marseille", version=installed_version)]
    )

    assert adopted(installs_file) == {
        "cbd-marseille": {"identifier": MARSEILLE_ID, "version": installed_version}
    }


REFUSED = {
    "newer-than-the-index": dict(version="1.2"),
    "unparseable-installed-version": dict(version="v1.0"),
    "no-installed-version": dict(version=None),
    "identifier-mismatch": dict(identifier="org.example/deck/cbd-marseille"),
    "wrong-directory-name": dict(folder="marseille"),
}


@pytest.mark.parametrize("case", REFUSED.values(), ids=REFUSED.keys())
def test_a_deck_the_index_does_not_vouch_for_is_not_adopted(installs_file, decks_root, case):
    folder = case.pop("folder", "cbd-marseille")

    assert not deck_installs.adopt([marseille("1.1")], [deck(decks_root / folder, **case)])
    assert not installs_file.exists()


def test_an_unparseable_index_version_adopts_nothing(installs_file, decks_root):
    deck_installs.adopt([marseille("1.1-beta")], [deck(decks_root / "cbd-marseille")])

    assert not installs_file.exists()


def test_a_deck_outside_the_primary_root_is_not_adopted(installs_file, tmp_path, decks_root):
    deck_installs.adopt([marseille()], [deck(tmp_path / "external" / "cbd-marseille")])

    assert not installs_file.exists()


def test_a_recorded_deck_is_not_rewritten(installs_file, decks_root):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)
    stamp = os.stat(installs_file).st_mtime_ns
    before = installs_file.read_bytes()

    assert not deck_installs.adopt([marseille()], [deck(decks_root / "cbd-marseille")])

    assert os.stat(installs_file).st_mtime_ns == stamp
    assert installs_file.read_bytes() == before


def test_adoption_writes_once_for_many_decks_and_keeps_other_records(installs_file, decks_root):
    deck_installs.record("other", "org.example/deck/other", "3", SHA)
    aquatic = catalog_entry("aquatic-tarot", version="2.0")
    decks = [
        deck(decks_root / "cbd-marseille"),
        deck(decks_root / "aquatic-tarot", identifier=aquatic.identifier, version="2.0"),
    ]

    deck_installs.adopt([marseille(), aquatic], decks)

    assert set(adopted(installs_file)) == {"other", "cbd-marseille", "aquatic-tarot"}
    assert adopted(installs_file)["other"]["sha256"] == SHA


def test_a_hand_edit_is_read_again(installs_file, decks_root):
    deck_installs.record("cbd-marseille", MARSEILLE_ID, "1.0", SHA)
    assert deck_installs.installed(deck(decks_root / "cbd-marseille")).version == "1.0"

    installs_file.write_text(
        f'[decks."cbd-marseille"]\nidentifier = "{MARSEILLE_ID}"\nversion = "0.9.1"\n'
    )

    assert deck_installs.installed(deck(decks_root / "cbd-marseille")) == InstallRecord(
        MARSEILLE_ID, "0.9.1"
    )
