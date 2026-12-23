import pytest

from tarot_canvas.models import deck_installs, deck_updates
from tarot_canvas.models.arcana_backend import load_deck
from tarot_canvas.ui.catalog import updates as updates_module
from tarot_canvas.ui.catalog.client import deck_catalog
from tarot_canvas.ui.catalog.updates import start_deck_updates
from tarot_canvas.utils.package_download import DownloadFailure, FailureKind
from tests.unit.test_deck_updates import ENTRY, IDENTIFIER, NAME, tarot, write_deck
from tests.unit.test_library_model import catalog_entry

__all__ = ["tarot"]  # a fixture

AQUATIC = catalog_entry("aquatic-tarot", version="3.0")


@pytest.fixture
def library(qapp, tarot, stub_deck_library, monkeypatch):
    """A library of what the decks folder holds: Marseille 1.0, recorded."""
    write_deck(tarot / "decks" / NAME, "1.0")
    deck_installs.record(NAME, IDENTIFIER, "1.0")
    stub_deck_library.decks = lambda: [
        load_deck(str(path)) for path in sorted((tarot / "decks").iterdir())
    ]
    return stub_deck_library


@pytest.fixture
def entries(monkeypatch):
    """The catalog's entries, for the test to change."""
    entries = [ENTRY]
    monkeypatch.setattr(deck_catalog(), "entries", lambda: list(entries))
    return entries


@pytest.fixture
def start(qtbot, library):
    from PyQt6.QtCore import QObject

    parent = QObject()
    yield lambda: start_deck_updates(parent)
    parent.deleteLater()


def unpacked(tarot, version="1.1", **fields):
    return write_deck(tarot / ".staging" / "unpacked", version, **fields)


def test_a_newer_version_is_downloaded_and_left_waiting(start, entries, fake_downloads, tarot):
    start()
    (job,) = fake_downloads
    assert job.started and job.unpack_only
    assert (job.url, job.size, job.sha256) == (
        ENTRY.package_url,
        ENTRY.package_size,
        ENTRY.package_sha256,
    )

    job.succeeded.emit(str(unpacked(tarot)))

    assert deck_updates.pending(NAME).version == "1.1"
    assert load_deck(str(tarot / "decks" / NAME)).metadata.version == "1.0"


def test_an_update_already_waiting_is_not_downloaded_again(start, entries, fake_downloads, tarot):
    deck_updates.stage(unpacked(tarot), NAME, ENTRY)
    start()
    assert fake_downloads == []


@pytest.mark.parametrize("bad", ["identifier", "unloadable"])
def test_a_bad_package_leaves_nothing(start, entries, fake_downloads, tarot, bad):
    start()
    folder = unpacked(tarot, identifier="land.arcana/deck/other")
    if bad == "unloadable":
        (folder / "deck.toml").write_text("[deck]\n")

    fake_downloads[0].succeeded.emit(str(folder))

    assert deck_updates.pending(NAME) is None
    assert not folder.exists()
    assert not (tarot / ".staging" / "updates").exists()


def test_a_failure_is_not_retried_in_the_same_session(start, entries, fake_downloads):
    start()
    fake_downloads[0].failed.emit(DownloadFailure(FailureKind.NETWORK, "offline"))
    deck_catalog().entries_changed.emit()
    assert len(fake_downloads) == 1


def test_updates_download_one_at_a_time(start, entries, fake_downloads, tarot):
    write_deck(tarot / "decks" / "aquatic-tarot", "1.0", identifier=AQUATIC.identifier)
    deck_installs.record("aquatic-tarot", AQUATIC.identifier, "1.0")
    entries.append(AQUATIC)

    start()
    assert [job.dest.name for job in fake_downloads] == ["aquatic-tarot"]
    fake_downloads[0].failed.emit(DownloadFailure(FailureKind.HTTP, "404"))
    assert [job.dest.name for job in fake_downloads] == ["aquatic-tarot", NAME]


def test_an_index_that_arrives_later_is_checked(start, entries, fake_downloads):
    entries.clear()
    start()
    assert fake_downloads == []

    entries.append(ENTRY)
    deck_catalog().entries_changed.emit()
    assert len(fake_downloads) == 1


def test_quitting_cancels_the_download_and_starts_no_other(start, entries, fake_downloads, tarot):
    write_deck(tarot / "decks" / "aquatic-tarot", "1.0", identifier=AQUATIC.identifier)
    deck_installs.record("aquatic-tarot", AQUATIC.identifier, "1.0")
    entries.append(AQUATIC)

    start().stop()

    assert [job.cancelled for job in fake_downloads] == [True]


@pytest.mark.parametrize(
    ("identifier", "activated"),
    [(IDENTIFIER, True), ("org.example/deck/mine", False)],
)
def test_only_a_deck_the_app_updates_starts_the_catalog(
    start, library, fake_downloads, tarot, monkeypatch, identifier, activated
):
    deck = write_deck(tarot / "decks" / "only", "1.0", identifier=identifier)
    library.decks = lambda: [load_deck(str(deck))]
    calls = []
    monkeypatch.setattr(updates_module.deck_catalog(), "activate", lambda: calls.append(1))

    start()

    assert bool(calls) is activated
