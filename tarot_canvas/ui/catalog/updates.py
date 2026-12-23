"""Downloads newer versions of installed decks in the background, for the next launch"""

import logging
import os
from collections import deque
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QObject, pyqtSlot

from tarot_canvas.models import deck_updates
from tarot_canvas.models.catalog import CatalogEntry, update_for, updates_itself
from tarot_canvas.models.deck_library import deck_library, is_removable
from tarot_canvas.ui.catalog import downloads
from tarot_canvas.ui.catalog.client import deck_catalog
from tarot_canvas.utils.package_download import DownloadFailure, PackageDownload
from tarot_canvas.utils.path_helper import get_decks_directory, get_staging_directory

log = logging.getLogger(__name__)


class DeckUpdates(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._queue: deque[tuple[str, CatalogEntry]] = deque()
        self._tried: set[tuple[str, str]] = set()  # (folder name, version), once a session
        self._current: tuple[str, CatalogEntry] | None = None
        self._download: PackageDownload | None = None

    def start(self) -> None:
        catalog = deck_catalog()
        catalog.entries_changed.connect(self.check)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)
        if any(updates_itself(d) and is_removable(d) for d in deck_library.installed()):
            catalog.activate()
        # A Library open at launch may have activated it before we were listening
        self.check()

    @pyqtSlot()
    def check(self) -> None:
        """Queue every installed deck the catalog has a newer version of"""
        entries = deck_catalog().entries()
        for deck in deck_library.installed():
            entry = update_for(deck, entries)
            if entry is None:
                continue
            name = Path(os.path.realpath(deck.root_path)).name
            if (name, entry.version) in self._tried:
                continue
            self._tried.add((name, entry.version))
            waiting = deck_updates.pending(name)
            if waiting is not None and waiting.version == entry.version:
                log.info("%s %s is waiting for the next launch", name, entry.version)
                continue
            self._queue.append((name, entry))
        self._next()

    @pyqtSlot()
    def stop(self) -> None:
        self._queue.clear()
        if self._download is not None:
            self._download.cancel()

    def _next(self) -> None:
        if self._download is not None or not self._queue:
            return
        self._current = name, entry = self._queue.popleft()
        log.info("Downloading %s %s", name, entry.version)
        self._download = downloads.DOWNLOAD_FACTORY(
            entry.package_url,
            entry.package_size,
            entry.package_sha256,
            get_decks_directory()[0] / name,
            get_staging_directory(),
            parent=self,
            unpack_only=True,
        )
        self._download.succeeded.connect(self._on_unpacked)
        self._download.failed.connect(self._on_failed)
        self._download.start()

    @pyqtSlot(str)
    def _on_unpacked(self, path: str) -> None:
        name, entry = self._finish()
        try:
            deck_updates.stage(Path(path), name, entry)
        except Exception as e:
            log.warning("Could not keep the update of %s to %s: %s", name, entry.version, e)
        else:
            log.info("%s %s is waiting for the next launch", name, entry.version)
        self._next()

    @pyqtSlot(object)
    def _on_failed(self, failure: DownloadFailure) -> None:
        name, entry = self._finish()
        log.warning(
            "Could not download %s %s: %s: %s",
            name,
            entry.version,
            failure.kind.value,
            failure.detail,
        )
        self._next()

    def _finish(self) -> tuple[str, CatalogEntry]:
        assert self._current is not None and self._download is not None
        current, self._current = self._current, None
        self._download.deleteLater()
        self._download = None
        return current


def start_deck_updates(parent: QObject) -> DeckUpdates:
    updates = DeckUpdates(parent)
    updates.start()
    return updates
