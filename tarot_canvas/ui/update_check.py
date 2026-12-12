"""Whether a newer release is out: asked once per launch, by the Mac bundle only

It offers the release's page and never downloads or installs anything.
"""

import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QAbstractButton, QMessageBox, QWidget

from tarot_canvas._version import __version__
from tarot_canvas.settings import get_skipped_update, get_update_check, set_skipped_update
from tarot_canvas.ui.catalog.client import QtTransport
from tarot_canvas.ui.strings import UPDATES
from tarot_canvas.utils.path_helper import running_from_bundle

# GitHub's latest release already leaves out drafts and prereleases
LATEST_URL = "https://api.github.com/repos/arcanaland/tarot-canvas/releases/latest"
RELEASE_PAGE = "https://github.com/arcanaland/tarot-canvas/releases/tag/{tag}"

# for testing
URL_ENV = "TAROT_CANVAS_UPDATE_URL"

_VERSION = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)")

type Version = tuple[int, int, int]
type ReplyCallback = Callable[[int | None, bytes, str | None, str | None], None]

log = logging.getLogger(__name__)


class Transport(Protocol):
    def get(self, url: str, *, etag: str | None = None, callback: ReplyCallback) -> None: ...


@dataclass(frozen=True)
class LatestRelease:
    tag: str
    version: Version

    @property
    def name(self) -> str:
        return ".".join(str(part) for part in self.version)


def parse_version(text: str) -> Version | None:
    """A plain major.minor.patch, else None"""
    match = _VERSION.fullmatch(text)
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def parse_tag(tag: str) -> Version | None:
    """A release tag's version: v and a major.minor.patch, else None"""
    return parse_version(tag[1:]) if tag.startswith("v") else None


def parse_latest(body: bytes) -> LatestRelease | None:
    """The release GitHub's latest-release reply names, if it has a tag this app can read"""
    try:
        data: object = json.loads(body)
    except (ValueError, RecursionError):
        return None
    match data:
        case {"tag_name": str(tag)}:
            version = parse_tag(tag)
            return LatestRelease(tag, version) if version is not None else None
        case _:
            return None


def release_page(tag: str) -> str:
    """The page for a release, built from its tag alone"""
    if parse_tag(tag) is None:
        raise ValueError(f"not a release tag: {tag!r}")
    return RELEASE_PAGE.format(tag=tag)


def should_offer(latest: LatestRelease, current: Version | None, skipped: str) -> bool:
    return current is not None and latest.tag != skipped and latest.version > current


class UpdateCheck(QObject):
    """One request for the latest release, and the offer of its page if it is newer"""

    def __init__(self, window: QWidget, transport: Transport | None = None) -> None:
        super().__init__(window)
        self._window = window
        self._transport: Transport = transport if transport is not None else QtTransport(self)
        self._url = os.environ.get(URL_ENV) or LATEST_URL
        self._latest: LatestRelease | None = None
        self.box: QMessageBox | None = None

    def start(self) -> None:
        log.info("asking %s for the latest release", self._url)
        self._transport.get(self._url, callback=self._on_reply)

    def _on_reply(
        self, status: int | None, body: bytes, _etag: str | None, error: str | None
    ) -> None:
        # A reply can land once quitting has deleted the window, and this with it
        if sip.isdeleted(self) or sip.isdeleted(self._window):
            return
        # A file:// reply has no status
        if error is not None or status not in (200, None):
            log.warning("update check %s: %s", self._url, error or f"HTTP {status}")
            return
        latest = parse_latest(body)
        if latest is None:
            log.warning("update check %s: no release tag in the reply", self._url)
            return
        skipped = get_skipped_update()
        if not should_offer(latest, parse_version(__version__), skipped):
            log.info(
                "update check: latest is %s, running %s%s",
                latest.tag,
                __version__,
                " (skipped)" if latest.tag == skipped else "",
            )
            return
        self._offer(latest)

    def _offer(self, latest: LatestRelease) -> None:
        self._latest = latest
        box = QMessageBox(self._window)
        box.setIcon(QMessageBox.Icon.Information)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setWindowTitle(UPDATES["title"])
        box.setText(UPDATES["message"].format(latest=latest.name, current=__version__))
        open_page = box.addButton(UPDATES["open_page"], QMessageBox.ButtonRole.AcceptRole)
        box.addButton(UPDATES["skip_version"], QMessageBox.ButtonRole.ActionRole)
        later = box.addButton(UPDATES["later"], QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(open_page)
        box.setEscapeButton(later)
        box.buttonClicked.connect(self._chosen)
        self.box = box
        # A sheet on macOS, and no nested event loop
        box.open()

    def _chosen(self, button: QAbstractButton) -> None:
        if self.box is None or self._latest is None:
            return
        tag = self._latest.tag
        match self.box.buttonRole(button):
            case QMessageBox.ButtonRole.AcceptRole:
                QDesktopServices.openUrl(QUrl(release_page(tag)))
            case QMessageBox.ButtonRole.ActionRole:
                set_skipped_update(tag)
            case _:
                pass


def start_update_check(window: QWidget, transport: Transport | None = None) -> UpdateCheck | None:
    """Ask once, from a bundled build with the check on; the caller keeps it alive"""
    if not running_from_bundle() or not get_update_check():
        return None
    check = UpdateCheck(window, transport)
    check.start()
    return check
