"""Download and install a deck

TODO: This will eventually be replaced by libarcana.
"""

import contextlib
import enum
import hashlib
import os
import traceback
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from tarot_canvas.models.deck_container import ContainerError
from tarot_canvas.models.deck_install import (
    InstallError,
    InstallReason,
    install_container,
    install_local,
    open_local,
)


class FailureKind(enum.Enum):
    NETWORK = "network"
    HTTP = "http"
    INTEGRITY = "integrity"
    CONTAINER = "container"
    DESTINATION_EXISTS = "destination exists"
    FILESYSTEM = "filesystem"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class DownloadFailure:
    kind: FailureKind
    detail: str


def failure_for(exc):
    if isinstance(exc, ContainerError):
        return DownloadFailure(FailureKind.CONTAINER, str(exc))
    if isinstance(exc, InstallError):
        if exc.reason is InstallReason.DESTINATION_EXISTS:
            return DownloadFailure(FailureKind.DESTINATION_EXISTS, str(exc))
        return DownloadFailure(FailureKind.FILESYSTEM, str(exc))
    if isinstance(exc, OSError):
        return DownloadFailure(FailureKind.FILESYSTEM, str(exc))
    # The container is the only untrusted input
    detail = "".join(traceback.format_exception(exc))
    return DownloadFailure(FailureKind.CONTAINER, detail)


class _InstallReporter(QObject):
    """Lives on the GUI thread."""

    succeeded = pyqtSignal(str)
    failed = pyqtSignal(object)


class _InstallJob(QRunnable):
    def __init__(self, install, reporter):
        super().__init__()
        self._install = install
        self._reporter = reporter

    def run(self):
        try:
            path = self._install()
        except Exception as e:
            signal, value = self._reporter.failed, failure_for(e)
        else:
            signal, value = self._reporter.succeeded, str(path)
        # RuntimeError: its owner, and so its reporter, was deleted meanwhile.
        with contextlib.suppress(RuntimeError):
            signal.emit(value)


class FileJob(QObject):
    """Unpack a container file the user has, off the GUI thread: to install it, or to open it"""

    succeeded = pyqtSignal(str)  # the deck root
    failed = pyqtSignal(object)  # a DownloadFailure

    def __init__(self, call, parent=None):
        super().__init__(parent)
        self._call = call
        self._reporter = _InstallReporter(self)
        self._reporter.succeeded.connect(self.succeeded)
        self._reporter.failed.connect(self.failed)

    @classmethod
    def install(cls, container, decks_root, staging_root, parent=None):
        return cls(partial(install_local, container, decks_root, staging_root), parent)

    @classmethod
    def open(cls, container, staging_root, parent=None):
        return cls(partial(open_local, container, staging_root), parent)

    def start(self):
        QThreadPool.globalInstance().start(_InstallJob(self._call, self._reporter))


class _Phase(enum.Enum):
    IDLE = enum.auto()
    DOWNLOADING = enum.auto()
    INSTALLING = enum.auto()


class PackageDownload(QObject):
    progress = pyqtSignal("qint64", "qint64")  # received, total
    succeeded = pyqtSignal(str)  # the installed deck root, or with unpack_only the unpacked one
    failed = pyqtSignal(object)  # a DownloadFailure

    def __init__(
        self,
        url: QUrl | str,
        size: int,
        sha256: str,
        dest: str | os.PathLike[str],
        staging_root: str | os.PathLike[str],
        network: QNetworkAccessManager | None = None,
        parent: QObject | None = None,
        unpack_only: bool = False,
    ) -> None:
        """With unpack_only the deck is left in a new folder under staging_root, dest untouched"""
        super().__init__(parent)
        self._url = QUrl(url)
        self._size = int(size)
        self._sha256 = sha256.lower()
        self._dest = Path(dest)
        self._staging_root = Path(staging_root)
        self._network = network
        self._unpack_only = unpack_only
        self._reporter = _InstallReporter(self)
        self._reporter.succeeded.connect(self._on_installed)
        self._reporter.failed.connect(self._fail)
        self._phase = _Phase.IDLE
        self._reply = None
        self._file = None

    @property
    def part_path(self) -> Path:
        # An update and a fresh install of the same deck can run at once
        kind = ".update" if self._unpack_only else ""
        return self._staging_root / f"{self._dest.name}{kind}.tarotdeck.part"

    def is_running(self):
        return self._phase is not _Phase.IDLE

    def start(self) -> None:
        if self.is_running():
            return
        self._phase = _Phase.DOWNLOADING
        self._received = 0
        self._hash = hashlib.sha256()
        self._cancelled = False
        self._failure = None

        if not self._unpack_only and os.path.lexists(self._dest):
            self._fail_soon(FailureKind.DESTINATION_EXISTS, str(self._dest))
            return
        try:
            self._staging_root.mkdir(parents=True, exist_ok=True)
            self._file = open(self.part_path, "wb")  # noqa: SIM115 - closed in _close_file
        except OSError as e:
            self._fail_soon(FailureKind.FILESYSTEM, str(e))
            return

        if self._network is None:
            self._network = QNetworkAccessManager(self)
        request = QNetworkRequest(self._url)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        self._reply = self._network.get(request)
        self._reply.readyRead.connect(self._on_ready_read)
        self._reply.finished.connect(self._on_finished)

    def cancel(self):
        """Abort the download. Once installing has begun it runs to its end."""
        if self._phase is _Phase.DOWNLOADING and self._reply is not None:
            self._cancelled = True
            self._reply.abort()

    # --- download -----------------------------------------------------------------

    def _on_ready_read(self):
        reply = self._reply
        if reply is None or self._failure is not None:
            return
        data = reply.readAll().data()
        if not data or _http_status(reply) >= 400:
            return  # an error page is not the package
        self._received += len(data)
        if self._received > self._size:
            self._abort(FailureKind.INTEGRITY, f"more than the declared {self._size} bytes")
            return
        try:
            self._file.write(data)
        except OSError as e:
            self._abort(FailureKind.FILESYSTEM, str(e))
            return
        self._hash.update(data)
        self.progress.emit(self._received, self._size)

    def _abort(self, kind, detail):
        self._failure = DownloadFailure(kind, detail)
        self._reply.abort()

    def _on_finished(self) -> None:
        self._on_ready_read()  # anything that arrived with finished
        reply, self._reply = self._reply, None
        reply.deleteLater()
        self._close_file()

        failure = self._failure or self._transport_failure(reply)
        if failure is None and self._cancelled:
            failure = DownloadFailure(FailureKind.CANCELLED, "cancelled")
        if failure is None and self._received != self._size:
            detail = f"{self._received} bytes, expected {self._size}"
            failure = DownloadFailure(FailureKind.INTEGRITY, detail)
        if failure is None and self._hash.hexdigest() != self._sha256:
            detail = f"sha256 {self._hash.hexdigest()}, expected {self._sha256}"
            failure = DownloadFailure(FailureKind.INTEGRITY, detail)
        if failure is not None:
            self._fail(failure)
            return

        self._phase = _Phase.INSTALLING
        if self._unpack_only:
            install = partial(open_local, self.part_path, self._staging_root)
        else:
            install = partial(install_container, self.part_path, self._dest, self._staging_root)
        job = _InstallJob(install, self._reporter)
        QThreadPool.globalInstance().start(job)

    def _transport_failure(self, reply):
        error = reply.error()
        if error == QNetworkReply.NetworkError.NoError:
            return None
        if self._cancelled and error == QNetworkReply.NetworkError.OperationCanceledError:
            return DownloadFailure(FailureKind.CANCELLED, "cancelled")
        status = _http_status(reply)
        if status >= 400:
            return DownloadFailure(FailureKind.HTTP, f"HTTP {status}: {reply.errorString()}")
        return DownloadFailure(FailureKind.NETWORK, f"{error.name}: {reply.errorString()}")

    # --- outcomes -----------------------------------------------------------------

    def _fail_soon(self, kind, detail):
        failure = DownloadFailure(kind, detail)
        QTimer.singleShot(0, lambda: self._fail(failure))

    def _fail(self, failure):
        self._end()
        self.failed.emit(failure)

    def _on_installed(self, path):
        self._end()
        self.succeeded.emit(path)

    def _end(self):
        self._close_file()
        self.part_path.unlink(missing_ok=True)
        self._phase = _Phase.IDLE

    def _close_file(self):
        if self._file is not None:
            self._file.close()
            self._file = None


def _http_status(reply):
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    return int(status) if status is not None else 0
