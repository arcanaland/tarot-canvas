import json
from collections.abc import Iterator

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QMessageBox, QWidget

from tarot_canvas.settings import (
    UPDATES_CHECK_KEY,
    UPDATES_SKIPPED_KEY,
    get_settings,
    get_skipped_update,
    set_skipped_update,
    set_update_check,
)
from tarot_canvas.ui import update_check
from tarot_canvas.ui.strings import UPDATES
from tarot_canvas.ui.update_check import LATEST_URL, UpdateCheck, start_update_check
from tarot_canvas.utils import bundle_name, path_helper

RUNNING = "1.10.1"


class FakeTransport:
    def __init__(self) -> None:
        self.requests: list[str] = []
        self._pending: list[update_check.ReplyCallback] = []

    def get(
        self, url: str, *, etag: str | None = None, callback: update_check.ReplyCallback
    ) -> None:
        self.requests.append(url)
        self._pending.append(callback)

    def reply(self, status: int | None = 200, body: bytes = b"", error: str | None = None) -> None:
        self._pending.pop(0)(status, body, None, error)


def latest(tag: str) -> bytes:
    return json.dumps({"tag_name": tag, "html_url": "https://example.com/elsewhere"}).encode()


@pytest.fixture
def bundled(monkeypatch: pytest.MonkeyPatch) -> None:
    """A frozen build, keeping the settings store every other test uses"""
    monkeypatch.setattr(path_helper, "_is_frozen", lambda: True)
    monkeypatch.setattr(bundle_name, "bundle_identifier", lambda: None)


@pytest.fixture(autouse=True)
def running(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update_check, "__version__", RUNNING)
    monkeypatch.delenv(update_check.URL_ENV, raising=False)


@pytest.fixture
def window(qtbot) -> Iterator[QWidget]:
    widget = QWidget()
    qtbot.addWidget(widget)
    yield widget
    for box in boxes(widget):
        box.close()


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    urls: list[str] = []

    def record(url: QUrl) -> bool:
        urls.append(url.toString())
        return True

    monkeypatch.setattr(update_check.QDesktopServices, "openUrl", record)
    return urls


def boxes(window: QWidget) -> list[QMessageBox]:
    return window.findChildren(QMessageBox)


def checked(window: QWidget, body: bytes) -> UpdateCheck:
    transport = FakeTransport()
    check = start_update_check(window, transport)
    assert check is not None
    transport.reply(body=body)
    return check


def press(box: QMessageBox, text: str) -> None:
    (button,) = (button for button in box.buttons() if button.text() == text)
    button.click()


def test_no_request_outside_a_bundle(window: QWidget) -> None:
    transport = FakeTransport()
    assert start_update_check(window, transport) is None
    assert transport.requests == []


def test_no_request_with_the_check_off(window: QWidget, bundled: None) -> None:
    set_update_check(False)
    transport = FakeTransport()
    assert start_update_check(window, transport) is None
    assert transport.requests == []


def test_the_check_is_on_by_default(window: QWidget, bundled: None) -> None:
    transport = FakeTransport()
    assert start_update_check(window, transport) is not None
    assert transport.requests == [LATEST_URL]
    assert not get_settings().contains(UPDATES_CHECK_KEY)


def test_the_url_can_be_overridden(
    window: QWidget, bundled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(update_check.URL_ENV, "file:///tmp/latest.json")
    transport = FakeTransport()
    start_update_check(window, transport)
    assert transport.requests == ["file:///tmp/latest.json"]


def test_a_newer_release_is_offered_over_the_window(window: QWidget, bundled: None) -> None:
    check = checked(window, latest("v1.11.0"))

    (box,) = boxes(window)
    assert box is check.box
    assert box.isVisible()
    assert box.text() == UPDATES["message"].format(latest="1.11.0", current=RUNNING)
    roles = {box.buttonRole(button): button.text() for button in box.buttons()}
    assert roles == {
        QMessageBox.ButtonRole.AcceptRole: UPDATES["open_page"],
        QMessageBox.ButtonRole.ActionRole: UPDATES["skip_version"],
        QMessageBox.ButtonRole.RejectRole: UPDATES["later"],
    }
    assert box.defaultButton().text() == UPDATES["open_page"]
    assert box.escapeButton().text() == UPDATES["later"]


@pytest.mark.parametrize("tag", ["v1.10.1", "v1.9.0", "v1.11.0-rc1", "1.11.0"])
def test_a_release_not_newer_is_not_offered(window: QWidget, bundled: None, tag: str) -> None:
    checked(window, latest(tag))
    assert boxes(window) == []


def test_a_skipped_release_is_not_offered(window: QWidget, bundled: None) -> None:
    set_skipped_update("v1.11.0")
    checked(window, latest("v1.11.0"))
    assert boxes(window) == []


def test_a_release_after_the_skipped_one_is_offered(window: QWidget, bundled: None) -> None:
    set_skipped_update("v1.11.0")
    checked(window, latest("v1.11.1"))
    assert len(boxes(window)) == 1


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (403, latest("v1.11.0"), None),
        (404, b"", None),
        (None, b"", "HostNotFoundError: Host not found"),
        (200, b"<html>", None),
        (200, b"[]", None),
    ],
)
def test_a_failed_check_offers_nothing(
    window: QWidget, bundled: None, status: int | None, body: bytes, error: str | None
) -> None:
    transport = FakeTransport()
    start_update_check(window, transport)
    transport.reply(status, body, error)
    assert boxes(window) == []


def test_a_file_reply_has_no_status_and_counts(window: QWidget, bundled: None) -> None:
    transport = FakeTransport()
    start_update_check(window, transport)
    transport.reply(None, latest("v99.0.0"))
    assert len(boxes(window)) == 1


def test_open_opens_the_tags_page_and_nothing_from_the_reply(
    window: QWidget, bundled: None, opened: list[str]
) -> None:
    check = checked(window, latest("v1.11.0"))
    assert check.box is not None
    press(check.box, UPDATES["open_page"])

    assert opened == ["https://github.com/arcanaland/tarot-canvas/releases/tag/v1.11.0"]
    assert not get_settings().contains(UPDATES_SKIPPED_KEY)


def test_skip_stores_the_tag(window: QWidget, bundled: None, opened: list[str]) -> None:
    check = checked(window, latest("v1.11.0"))
    assert check.box is not None
    press(check.box, UPDATES["skip_version"])

    assert get_skipped_update() == "v1.11.0"
    assert opened == []


def test_later_stores_nothing(window: QWidget, bundled: None, opened: list[str]) -> None:
    check = checked(window, latest("v1.11.0"))
    assert check.box is not None
    press(check.box, UPDATES["later"])

    assert not get_settings().contains(UPDATES_SKIPPED_KEY)
    assert opened == []


def test_a_reply_after_the_window_is_gone_does_nothing(qapp, bundled: None) -> None:
    widget = QWidget()
    transport = FakeTransport()
    check = start_update_check(widget, transport)
    sip.delete(widget)
    assert check is not None and sip.isdeleted(check)

    transport.reply(body=latest("v1.11.0"))
