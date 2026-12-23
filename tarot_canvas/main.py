import argparse
import logging
import os
import sys
import urllib.parse
from importlib.resources import files
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from tarot_canvas.models import deck_updates
from tarot_canvas.models.deck_library import deck_library
from tarot_canvas.models.reference_deck import ReferenceDeck
from tarot_canvas.ui import typography
from tarot_canvas.ui.catalog.updates import start_deck_updates
from tarot_canvas.ui.main_window import MainWindow
from tarot_canvas.ui.strings import MAIN_WINDOW, SETUP
from tarot_canvas.ui.style.theme_manager import ThemeManager
from tarot_canvas.ui.update_check import start_update_check
from tarot_canvas.utils import crash_log
from tarot_canvas.utils.bundle_name import set_bundle_name
from tarot_canvas.utils.logger import configure_logging

log = logging.getLogger(__name__)


class DeckDownloadThread(QThread):
    progress_update = pyqtSignal(int, str)
    download_complete = pyqtSignal(bool, str)

    def run(self):
        try:
            # Call the download function with our own progress callback
            ReferenceDeck.download_reference_deck(progress_callback=self.update_progress)
            self.download_complete.emit(True, "")
        except Exception as e:
            self.download_complete.emit(False, str(e))

    def update_progress(self, percent, key):
        self.progress_update.emit(percent, key)


class SetupDialog(QDialog):
    """Initial setup dialog that handles reference deck download"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(SETUP["title"])
        self.setMinimumSize(400, 200)

        # Try to set the app icon
        try:
            ICON_PATH = files("tarot_canvas.resources.icons").joinpath("icon.png")
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        except Exception:
            pass

        # Create layout
        layout = QVBoxLayout(self)

        # Add welcome message
        welcome_label = QLabel(SETUP["welcome"])
        typography.apply(welcome_label, typography.Role.HEADING_1)
        welcome_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(welcome_label)

        # Add description
        desc_label = QLabel(SETUP["description"])
        desc_label.setWordWrap(True)
        desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(desc_label)

        # Add progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        # Add status label
        self.status_label = QLabel(SETUP["preparing"])
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status_label)

        # Add retry button (hidden initially)
        self.retry_button = QPushButton(SETUP["retry"])
        self.retry_button.setIcon(QIcon.fromTheme("view-refresh"))
        self.retry_button.clicked.connect(self.start_download)
        self.retry_button.hide()
        layout.addWidget(self.retry_button)

        # Download success flag
        self.download_success = False

        # Start the download automatically
        QThread.msleep(500)  # Small delay to ensure UI is shown
        self.start_download()

    def start_download(self):
        # Hide retry button if shown
        self.retry_button.hide()

        # Reset progress
        self.progress_bar.setValue(0)
        self.status_label.setText(SETUP["starting"])

        # Create and start download thread
        self.download_thread = DeckDownloadThread()
        self.download_thread.progress_update.connect(self.update_progress)
        self.download_thread.download_complete.connect(self.handle_download_completion)
        self.download_thread.start()

    def update_progress(self, percent, key):
        self.progress_bar.setValue(percent)
        self.status_label.setText(SETUP[key])

    def handle_download_completion(self, success, error):
        if success:
            self.download_success = True
            self.status_label.setText(SETUP["complete"])
            self.progress_bar.setValue(100)

            # Close the dialog after a short delay
            QThread.msleep(1000)
            self.accept()
        else:
            self.download_success = False
            self.status_label.setText(SETUP["failed"].format(error=error))
            self.retry_button.show()


def _apply_deck_updates() -> None:
    """Swap in the updates an earlier session downloaded, before anything holds a deck"""
    restored = deck_updates.purge_leftovers()
    applied = deck_updates.apply_pending()
    if restored or applied:
        deck_library.rescan()


def main() -> int:
    log_file = configure_logging()
    crash_log.install(log_file, abort=crash_log.is_devel())

    # Suppress Qt warnings about Wayland
    os.environ["QT_LOGGING_RULES"] = "qt.qpa.wayland=false"

    # for macOS
    set_bundle_name(MAIN_WINDOW["app_name"])

    # Initialize the application
    app = QApplication(sys.argv)
    app.setApplicationName("tarot-canvas")
    app.setApplicationDisplayName(MAIN_WINDOW["app_name"])
    app.setDesktopFileName(os.environ.get("FLATPAK_ID", "land.arcana.TarotCanvas"))
    app.setWindowIcon(QIcon(str(files("tarot_canvas.resources.icons").joinpath("icon.png"))))
    typography.install(app)

    log.info("Initializing theme manager")
    ThemeManager.get_instance().apply_at_startup()

    # Check if reference deck is already present
    needs_download = not ReferenceDeck.is_reference_deck_present()

    if not needs_download:
        ReferenceDeck.drop_retired_back()

    # If we need to download the reference deck, show setup dialog
    if needs_download:
        setup_dialog = SetupDialog()
        result = setup_dialog.exec()

        # If dialog was rejected or download failed, exit
        if not result or not setup_dialog.download_success:
            log.error("Reference deck download failed or was cancelled")
            return 1

        try:
            # Scan again to pick up the newly downloaded deck
            deck_library.rescan()
            if not deck_library.reference():
                log.error("Failed to load reference deck after download")
                QMessageBox.critical(
                    None,
                    SETUP["error"],
                    SETUP["load_failed"],
                )
                return 1
        except Exception as e:
            log.exception("Error loading reference deck: %s", e)
            QMessageBox.critical(None, SETUP["error"], SETUP["load_error"].format(error=e))
            return 1

    _apply_deck_updates()

    # Now that we have the reference deck, create and show main window
    main_window = MainWindow()
    main_window.show()

    # Process URI argument if provided
    process_uri_argument(app.arguments()[1:], main_window)

    # check for updates if on Mac / Windows
    _update_check = start_update_check(main_window)

    _deck_updates = start_deck_updates(main_window)

    # Run the application event loop
    exit_code = app.exec()

    # for some reason, if I don't manually delete the window here, the app sometimes
    # segfaults when exiting
    sip.delete(main_window)

    return exit_code


def process_uri_argument(args, main_window):
    """Open the card a tarot:// URI names, or the .tarotdeck a path or file:// URL names"""
    # Create argument parser
    parser = argparse.ArgumentParser(description=MAIN_WINDOW["app_name"])
    parser.add_argument("uri", nargs="?", help=SETUP["uri_help"])

    # Parse just the known args, ignoring Qt's own args
    known_args, _ = parser.parse_known_args(args)
    uri = known_args.uri
    if not uri:
        return

    if uri.startswith("tarot://"):
        # Parse the URI
        parsed_uri = urllib.parse.urlparse(uri)
        path = parsed_uri.netloc + parsed_uri.path

        # Remove any leading/trailing slashes
        card_id = path.strip("/")

        deck = deck_library.reference()
        card = deck.find_card(card_id) if deck and card_id else None
        if card:
            main_window.open_card_view(card, deck)
        elif card_id:
            log.warning("Card not found in the reference deck: %s", card_id)
        return

    container = _container_path(uri)
    if container is not None:
        main_window.open_deck_file_temporarily(container)


def _container_path(argument):
    """The .tarotdeck file a path or file:// URL names, if it exists"""
    if argument.startswith("file://"):
        argument = urllib.parse.unquote(urllib.parse.urlparse(argument).path)
    path = Path(argument)
    if path.suffix.lower() == ".tarotdeck" and path.is_file():
        return path
    return None


if __name__ == "__main__":
    sys.exit(main())
