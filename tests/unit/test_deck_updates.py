import errno
import os
import time

import pytest

from tarot_canvas import main as app_main
from tarot_canvas.models import deck_install, deck_installs, deck_updates
from tarot_canvas.models.arcana_backend import DeckLoadError, load_deck
from tarot_canvas.models.deck_installs import InstallRecord
from tarot_canvas.utils.path_helper import get_data_directory
from tests.conftest import MINIMAL_DECK_PATH
from tests.unit.test_library_model import catalog_entry

NAME = "cbd-marseille"
IDENTIFIER = f"land.arcana/deck/{NAME}"
ENTRY = catalog_entry("marseille", identifier=IDENTIFIER, version="1.1")
SEVEN = {"1.0": "Seven de Baton", "1.1": "Seven of Wands"}
DAY = 24 * 60 * 60


def write_deck(folder, version, identifier=IDENTIFIER):
    wands = folder / "h750" / "minor_arcana" / "wands"
    wands.mkdir(parents=True)
    (wands / "seven.png").write_bytes((MINIMAL_DECK_PATH / "h750/major_arcana/00.png").read_bytes())
    (folder / "names").mkdir()
    (folder / "names" / "en.toml").write_text(
        f'[name.card.minor_arcana.wands]\nseven = "{SEVEN[version]}"\n'
    )
    (folder / "deck.toml").write_text(
        f'[deck]\nschema_version = "2.0"\nname = "Marseille"\nversion = "{version}"\n'
        f'identifier = "{identifier}"\n'
    )
    return folder


def seven(folder):
    return load_deck(str(folder)).find_card("minor_arcana.wands.seven").display_name


@pytest.fixture
def tarot(tmp_path, monkeypatch):
    """A fresh data directory's tarot folder."""
    monkeypatch.setenv("HOME", str(tmp_path))  # macOS ignores XDG_DATA_HOME
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    root = get_data_directory("tarot")
    (root / "decks").mkdir(parents=True)
    return root


@pytest.fixture
def installed(tarot):
    """Marseille 1.0, recorded."""
    deck_installs.record(NAME, IDENTIFIER, "1.0")
    return write_deck(tarot / "decks" / NAME, "1.0")


@pytest.fixture
def updates(tarot):
    return tarot / ".staging" / "updates"


def stage(tarot, version="1.1", entry=ENTRY):
    deck_updates.stage(write_deck(tarot / ".staging" / "unpacked", version), NAME, entry)


def names(folder):
    return sorted(path.name for path in folder.iterdir())


# --- staging ---------------------------------------------------------------------


def test_a_staged_update_is_a_folder_and_a_marker(tarot, updates):
    stage(tarot)

    assert names(updates) == [NAME, f"{NAME}.toml"]
    assert deck_updates.pending(NAME) == deck_updates.PendingUpdate(
        IDENTIFIER, "1.1", ENTRY.package_sha256
    )
    assert names(tarot / ".staging") == ["updates"]


def test_a_package_holding_another_deck_is_not_kept(tarot, updates):
    unpacked = write_deck(tarot / ".staging" / "unpacked", "1.1", identifier="land.arcana/deck/x")

    with pytest.raises(ValueError, match="land.arcana/deck/x"):
        deck_updates.stage(unpacked, NAME, ENTRY)

    assert not unpacked.exists()
    assert not updates.exists()


def test_a_package_that_does_not_load_is_not_kept(tarot, updates):
    unpacked = tarot / ".staging" / "unpacked"
    unpacked.mkdir(parents=True)
    (unpacked / "deck.toml").write_text("[deck]\n")

    with pytest.raises(DeckLoadError):
        deck_updates.stage(unpacked, NAME, ENTRY)

    assert not unpacked.exists()
    assert not updates.exists()


def test_a_newer_update_replaces_the_waiting_one(tarot):
    stage(tarot)
    stage(tarot, entry=catalog_entry("marseille", identifier=IDENTIFIER, version="1.2"))

    assert deck_updates.pending(NAME).version == "1.2"


# --- applying --------------------------------------------------------------------


def test_a_waiting_update_replaces_the_deck_and_its_record(tarot, installed, updates):
    assert seven(installed) == "Seven de Baton"
    stage(tarot)

    assert deck_updates.apply_pending()

    assert seven(installed) == "Seven of Wands"
    assert deck_installs.installed(load_deck(str(installed))) == InstallRecord(
        IDENTIFIER, "1.1", ENTRY.package_sha256
    )
    assert names(updates) == []
    assert names(tarot / "decks") == [NAME]
    assert not deck_updates.apply_pending()


def test_a_removed_decks_update_is_discarded(tarot, updates):
    stage(tarot)

    assert not deck_updates.apply_pending()

    assert names(updates) == []
    assert names(tarot / "decks") == []


def test_an_unrecorded_deck_is_left_alone(tarot, installed, updates):
    deck_installs.forget(installed)
    stage(tarot)

    assert not deck_updates.apply_pending()

    assert seven(installed) == "Seven de Baton"
    assert names(updates) == []


def test_an_update_no_newer_than_the_record_is_discarded(tarot, installed, updates):
    deck_installs.record(NAME, IDENTIFIER, "1.1")
    stage(tarot)

    assert not deck_updates.apply_pending()
    assert names(updates) == []


def test_a_folder_without_a_marker_is_ignored(tarot, installed, updates):
    write_deck(updates / NAME, "1.1")

    assert not deck_updates.apply_pending()

    assert seven(installed) == "Seven de Baton"
    assert names(updates) == [NAME]


@pytest.mark.parametrize("text", ["not toml", 'identifier = "x"', "version = 1"])
def test_a_malformed_marker_is_ignored(tarot, installed, updates, text):
    write_deck(updates / NAME, "1.1")
    (updates / f"{NAME}.toml").write_text(text)

    assert not deck_updates.apply_pending()
    assert seven(installed) == "Seven de Baton"


def test_a_failed_swap_keeps_the_deck_and_the_update(tarot, installed, monkeypatch):
    stage(tarot)
    rename = os.rename

    def refuse(src, dst):
        if os.fspath(dst) == os.fspath(installed) and os.path.basename(src) == "new":
            raise OSError(errno.EIO, "no")
        rename(src, dst)

    monkeypatch.setattr(deck_install.os, "rename", refuse)
    assert not deck_updates.apply_pending()
    assert seven(installed) == "Seven de Baton"
    assert names(tarot / "decks") == [NAME]

    monkeypatch.setattr(deck_install.os, "rename", rename)
    assert deck_updates.apply_pending()
    assert seven(installed) == "Seven of Wands"


# --- leftovers -------------------------------------------------------------------


def leftovers(tarot):
    decks, staging = tarot / "decks", tarot / ".staging"
    made = [
        decks / "gone.deleted",
        decks / ".half.abc.partial",
        staging / "opened.open.abc",
        staging / "x.tarotdeck.part",
    ]
    for path in made[:3]:
        path.mkdir(parents=True)
        (path / "deck.toml").write_text("")
    made[3].write_text("")
    return made


def test_young_leftovers_are_kept(tarot):
    made = leftovers(tarot)
    assert not deck_updates.purge_leftovers(now=time.time() + DAY - 60)
    assert all(path.exists() for path in made)


def test_old_leftovers_are_deleted_but_decks_and_updates_are_not(tarot, installed, updates):
    made = leftovers(tarot)
    stage(tarot)

    assert not deck_updates.purge_leftovers(now=time.time() + DAY + 60)

    assert not any(path.exists() for path in made)
    assert installed.is_dir()
    assert deck_updates.pending(NAME) is not None


def test_a_deck_set_aside_by_an_interrupted_swap_is_restored(tarot, installed):
    installed.rename(installed.with_name(f".{NAME}.previous"))

    assert deck_updates.purge_leftovers()

    assert seven(installed) == "Seven de Baton"
    assert names(tarot / "decks") == [NAME]


def test_the_previous_copy_of_a_finished_swap_is_deleted(tarot, installed):
    write_deck(installed.with_name(f".{NAME}.previous"), "1.1")

    assert not deck_updates.purge_leftovers()

    assert seven(installed) == "Seven de Baton"
    assert names(tarot / "decks") == [NAME]


# --- at launch -------------------------------------------------------------------


@pytest.mark.parametrize("waiting", [True, False])
def test_launching_rescans_only_when_a_deck_changed(tarot, installed, monkeypatch, waiting):
    rescans = []
    monkeypatch.setattr(app_main.deck_library, "rescan", lambda: rescans.append(seven(installed)))
    if waiting:
        stage(tarot)

    app_main._apply_deck_updates()

    assert rescans == (["Seven of Wands"] if waiting else [])
