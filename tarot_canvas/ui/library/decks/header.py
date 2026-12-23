import html
from collections.abc import Callable, Sequence

from PyQt6.QtCore import QEvent, QPoint, QRect, QSettings, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFontMetrics, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tarot_canvas.models.deck_library import deck_library
from tarot_canvas.models.deck_types import Deck
from tarot_canvas.models.identifiers import PATTERN, resolve
from tarot_canvas.settings import (
    DECK_MAKERS_EXPANDED_DEFAULT,
    DECK_MAKERS_EXPANDED_KEY,
    get_settings,
)
from tarot_canvas.ui import typography, units
from tarot_canvas.ui.catalog.client import deck_catalog
from tarot_canvas.ui.copy_menu import add_copy_menu
from tarot_canvas.ui.icons import deck_icon
from tarot_canvas.ui.library.decks.deck_cover import DeckCover
from tarot_canvas.ui.library.decks.deck_metadata import (
    EXTRAS,
    MAKERS,
    buy_link,
    detail_sections,
    field_value,
    format_value,
    is_web_address,
    licence_link,
    licence_tooltip,
    links_for,
    pattern_label,
    reseat_note,
    row_identifier,
)
from tarot_canvas.ui.strings import DECK_VIEW, license_as_written, license_name
from tarot_canvas.ui.surrogate import has_row_cover, paint_row_banner
from tarot_canvas.ui.typography import wrapped_lines
from tarot_canvas.ui.widgets.cover_banner import (
    BANNER_PADDING,
    BANNER_SUBTEXT,
    BANNER_TEXT,
    CoverBanner,
    set_banner_text,
)
from tarot_canvas.ui.widgets.pane_text import link_html
from tarot_canvas.ui.widgets.placeholder_message import tint_icon
from tarot_canvas.ui.widgets.tag_chips import TagChips, normalized_tags, wrapping_chips

MEASURE_CHARACTERS = 85
DESCRIPTION_LINES = 3

BUY_ICON = "wallet-open"
FACT_ICONS: dict[str, Callable[[], QIcon]] = {
    "pattern": lambda: QIcon.fromTheme("table"),
    "count": deck_icon,
    "surrogate": lambda: QIcon.fromTheme("color-fill"),
    "licence": lambda: QIcon.fromTheme("license"),
}

EDGE_MARGIN = 2 * units.LARGE_SPACING


def measure():
    """The width of a line of text, in pixels at the current font"""
    return MEASURE_CHARACTERS * max(1, QFontMetrics(QApplication.font()).averageCharWidth())


def wrapped_height(text, font, width):
    if not text or width <= 0:
        return 0
    metrics = QFontMetrics(font)
    bounds = metrics.boundingRect(QRect(0, 0, width, 1 << 20), int(Qt.TextFlag.TextWordWrap), text)
    return bounds.height()


class HeaderFrame(QWidget):
    """The cover and a text column beside it; the first section's heading rule closes it

    A subclass sets text_container's layout.
    """

    def __init__(self, deck, parent=None, cover_cache=None):
        super().__init__(parent)
        self.deck = deck
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        outer = QVBoxLayout(self)
        outer.setSpacing(units.LARGE_SPACING)

        self.row = QHBoxLayout()
        self.row.setSpacing(units.LARGE_SPACING)
        self.cover = DeckCover(cover_cache)
        self.cover.set_deck(deck)
        self.row.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignTop)
        self.text_container = QWidget()
        self.row.addWidget(self.text_container, 1)
        outer.addLayout(self.row)
        self.set_padding(units.LARGE_SPACING)

    def measure(self):
        return measure()

    def set_padding(self, padding):
        """Above and below; the sides are always EDGE_MARGIN"""
        self.layout().setContentsMargins(EDGE_MARGIN, padding, EDGE_MARGIN, padding)

    def align_text(self, top):
        """The text column level with the cover's top, or centred beside it"""
        self.row.setAlignment(
            self.text_container,
            Qt.AlignmentFlag.AlignTop if top else Qt.AlignmentFlag.AlignVCenter,
        )


class DetailsForm(QWidget):
    """An installed deck's metadata, a labelled row per field it has, under group headings"""

    identifier_activated = pyqtSignal(str)
    deck_activated = pyqtSignal(str)  # an extra's root

    def __init__(
        self,
        deck: Deck,
        parent: QWidget | None = None,
        decks: Sequence[Deck] | None = None,
        entries: Sequence[object] | None = None,
        settings: QSettings | None = None,
        extras: Sequence[Deck] | None = None,
    ) -> None:
        super().__init__(parent)
        metadata = deck.metadata
        self._settings = settings if settings is not None else get_settings()
        self._decks = tuple(deck_library.installed()) if decks is None else tuple(decks)
        self._entries = tuple(deck_catalog().entries()) if entries is None else tuple(entries)
        self.form = form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(units.LARGE_SPACING)
        form.setVerticalSpacing(units.SMALL_SPACING)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.labels = {}
        self.paths = {}
        self.headings = {}
        self.reseat_note = None
        self.makers_button = None
        self._makers_rows = []
        extras = deck_library.extras_for(deck) if extras is None else tuple(extras)
        for section in detail_sections(metadata, self._decks, self._entries, extras):
            if section.key == MAKERS:
                self.makers_button = self._disclosure(section.label)
                form.addRow(self.makers_button)
                self.headings[section.key] = self.makers_button
            elif section.label:
                heading = self._heading(section.label)
                form.addRow(heading)
                self.headings[section.key] = heading
            for row in section.rows:
                name = QLabel(f"{row.label}:")
                name.setTextFormat(Qt.TextFormat.PlainText)
                name.setForegroundRole(QPalette.ColorRole.PlaceholderText)
                if row.key == "tags":
                    field = self._tag_chips(metadata.tags)
                elif row.key == EXTRAS:
                    field = self._deck_links(extras)
                else:
                    field = self._field(metadata, row.key, row.text)
                # A long address is one word; the pane is narrower than some
                field.setMinimumWidth(1)
                if row.key == "license":
                    field.setToolTip(license_as_written(metadata.license) or "")
                form.addRow(name, field)
                self.labels[row.key] = field
                self.paths[row.key] = row.path
                if section.key == MAKERS:
                    self._makers_rows.append(form.rowCount() - 1)
                note_text = reseat_note(metadata) if row.key == "pattern" else None
                if note_text:
                    note = self._plain(note_text)
                    typography.apply(note, typography.Role.SMALL)
                    note.setForegroundRole(QPalette.ColorRole.PlaceholderText)
                    # Under the pattern's value, not across both columns, so it reads as
                    # that value's note
                    form.setWidget(form.rowCount(), QFormLayout.ItemRole.FieldRole, note)
                    self.reseat_note = note
        if self.makers_button is not None:
            self.makers_button.setChecked(
                self._settings.value(
                    DECK_MAKERS_EXPANDED_KEY, DECK_MAKERS_EXPANDED_DEFAULT, type=bool
                )
            )
            self._apply_makers(self.makers_button.isChecked())
            self.makers_button.toggled.connect(self._on_makers_toggled)

    @staticmethod
    def _heading(text):
        heading = QLabel(text)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        typography.apply(heading, typography.Role.HEADING_4)
        heading.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        heading.setContentsMargins(0, units.LARGE_SPACING, 0, 0)
        return heading

    @staticmethod
    def _disclosure(text):
        button = QToolButton()
        button.setText(text)
        button.setCheckable(True)
        button.setAutoRaise(True)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        typography.apply(button, typography.Role.HEADING_4)
        button.setContentsMargins(0, units.LARGE_SPACING, 0, 0)
        return button

    def makers_expanded(self):
        return self.makers_button is not None and self.makers_button.isChecked()

    def set_makers_expanded(self, expanded):
        if self.makers_button is not None:
            self.makers_button.setChecked(bool(expanded))

    def _on_makers_toggled(self, expanded):
        self._settings.setValue(DECK_MAKERS_EXPANDED_KEY, bool(expanded))
        self._apply_makers(expanded)

    def _apply_makers(self, expanded):
        self.makers_button.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        for row in self._makers_rows:
            self.form.setRowVisible(row, expanded)

    @staticmethod
    def _plain(value):
        field = QLabel(value)
        field.setTextFormat(Qt.TextFormat.PlainText)
        field.setWordWrap(True)
        field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return field

    def _field(self, metadata, key, value):
        identifier = metadata.identifier if key == "identifier" else row_identifier(metadata, key)
        if identifier is not None:
            if key != "identifier" and self._is_linkable(identifier):
                return self._identifier_link(identifier, value)
            field = self._plain(value)
            if value == identifier:
                # Drawn as declared, so a near miss can be read character by character
                typography.apply(field, typography.Role.BODY, fixed=True)
            add_copy_menu(field, lambda: identifier)
            return field

        urls = links_for(key, metadata)
        address = licence_link(metadata) if key == "license" else value
        if urls:
            field = self._plain(value)
            field.setTextFormat(Qt.TextFormat.RichText)
            field.setText(link_html(format_value(field_value(metadata, key)), urls))
        elif key in ("website", "rights_status", "license") and is_web_address(address):
            field = self._plain(value)
            field.setTextFormat(Qt.TextFormat.RichText)
            field.setText(f'<a href="{html.escape(address)}">{html.escape(value)}</a>')
        else:
            return self._plain(value)
        field.setOpenExternalLinks(True)
        field.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        return field

    def _is_linkable(self, identifier):
        return is_linkable(identifier, self._decks, self._entries)

    def _identifier_link(self, identifier, value):
        field = self._plain(value)
        field.setTextFormat(Qt.TextFormat.RichText)
        field.setText(f'<a href="{html.escape(identifier)}">{html.escape(value)}</a>')
        field.setOpenExternalLinks(False)
        field.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        field.linkActivated.connect(self.identifier_activated)
        return field

    def _deck_links(self, decks: Sequence[Deck]) -> QLabel:
        """A line per deck, each opening it. By position: a deck may have no identifier"""
        field = self._plain("")
        field.setTextFormat(Qt.TextFormat.RichText)
        field.setText(
            "<br>".join(
                f'<a href="{number}">{html.escape(deck.metadata.name)}</a>'
                for number, deck in enumerate(decks)
            )
        )
        roots = [str(deck.root_path) for deck in decks]
        field.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        field.linkActivated.connect(lambda number: self.deck_activated.emit(roots[int(number)]))
        return field

    @staticmethod
    def _tag_chips(raw: object) -> TagChips:
        return wrapping_chips(normalized_tags(raw), measure())


def is_linkable(identifier, decks, entries):
    """Whether the app holds something an identifier link could open"""
    found = resolve(identifier, decks, entries)
    if found.kind == PATTERN:
        return bool(pattern_label(identifier))
    return found.deck is not None or found.entry is not None


class ElidedLabel(QLabel):
    """One line of plain text cut with ..."""

    def __init__(self, text="", parent=None, policy=QSizePolicy.Policy.Ignored):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(policy, QSizePolicy.Policy.Preferred)
        self.full_text = ""
        self.set_full_text(text)

    def set_full_text(self, text):
        self.full_text = " ".join((text or "").split())
        self._elide()

    def sizeHint(self):
        width = self.fontMetrics().horizontalAdvance(self.full_text) + 1
        return QSize(width, super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.updateGeometry()
            self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        width = self.width() if self.width() > 0 else measure()
        elided = self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideRight, width)
        if elided != self.text():
            self.setText(elided)


class ClampedLabel(QLabel):
    """Plain text wrapped to at most `max_lines`, the last cut with … if it runs over"""

    def __init__(self, text, max_lines, parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.max_lines = max_lines
        self.full_text = (text or "").strip()
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self._wrap(measure())

    def lines(self, width):
        if not self.full_text or width <= 0:
            return []
        return wrapped_lines(self.full_text, self.font(), width, self.max_lines)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return len(self.lines(width)) * self.fontMetrics().lineSpacing()

    def sizeHint(self):
        width = self.width() or measure()
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self):
        return QSize(0, self.fontMetrics().lineSpacing() if self.full_text else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._wrap(self.width())

    def _wrap(self, width):
        text = "\n".join(self.lines(width))
        if text != self.text():
            self.setText(text)
            self.updateGeometry()


class DeckHeader(HeaderFrame):
    """An installed deck's cover, name, credits, facts"""

    identifier_activated = pyqtSignal(str)
    # Whether the lines sit on the banner, once the header has decided
    _on_banner: bool | None = None

    def __init__(self, deck, parent=None, cover_cache=None, decks=None, entries=None):
        super().__init__(deck, parent, cover_cache)
        self._decks = tuple(deck_library.installed()) if decks is None else tuple(decks)
        self._entries = tuple(deck_catalog().entries()) if entries is None else tuple(entries)
        self._banner = CoverBanner()
        self.pane_button = None
        self.text_container.setLayout(self._build_text_column())
        self.cover.set_expanded(True)
        self.align_text(top=True)
        # A surrogate deck with no art makes its banner from its colour row
        self._row_banner = has_row_cover(self.deck, self.cover.path())
        banner = bool(self.cover.path()) or self._row_banner
        self._apply_banner_text(banner)
        self.set_padding(BANNER_PADDING if banner else units.LARGE_SPACING)

    # -- construction -----------------------------------------------------

    def _build_text_column(self):
        metadata = self.deck.metadata
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self.title_row = title_row = QHBoxLayout()
        title_row.setSpacing(units.LARGE_SPACING)

        # Cut too, so a long name can't hold the window open
        self.title_label = ElidedLabel(metadata.name, policy=QSizePolicy.Policy.Preferred)
        typography.apply(self.title_label, typography.Role.HEADING_1, primary=True)
        self.title_label.setToolTip(self.title_label.full_text)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        title_row.addWidget(self.title_label)
        title_row.addStretch()

        self.buy_button = self._build_buy_button()
        if self.buy_button is not None:
            title_row.addWidget(self.buy_button, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(title_row)

        self.credits_label = self._line(metadata.artist or "")
        column.addWidget(self.credits_label)

        column.addLayout(self._build_facts())

        # Off the banner, in the room the cover takes below it. Boxed with its gap above, so
        # hiding it while the details pane shows the whole text takes the gap too
        self.description_label = ClampedLabel(metadata.description or "", DESCRIPTION_LINES)
        self.description_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.description_box = QWidget()
        box = QVBoxLayout(self.description_box)
        box.setContentsMargins(0, BANNER_PADDING + units.LARGE_SPACING, 0, 0)
        box.addWidget(self.description_label)
        self.description_box.setVisible(bool(self.description_label.full_text))
        column.addWidget(self.description_box)
        return column

    def set_description_shown(self, shown):
        """Hidden while the details pane is open, which carries the description in full"""
        self.description_box.setVisible(bool(shown) and bool(self.description_label.full_text))

    def _line(self, text):
        label = ElidedLabel(text)
        label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setVisible(bool(label.full_text))
        return label

    def _build_facts(self) -> QHBoxLayout:
        """The pattern, card count and licence, each after its icon; the pattern and licence
        only when the deck has them"""
        metadata = self.deck.metadata
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(units.LARGE_SPACING)

        self.facts = {}
        self.count_label = QLabel(DECK_VIEW["card_count"].format(count=len(self.deck.cards)))

        self.pattern_label = None
        surrogate = self.deck.is_surrogate_deck
        label = pattern_label(metadata.pattern)
        if label and is_linkable(metadata.pattern, self._decks, self._entries):
            link = f'<a href="{html.escape(metadata.pattern)}">{html.escape(label)}</a>'
            if surrogate:
                link = DECK_VIEW["surrogate_marked"].format(
                    text=link, surrogate=html.escape(DECK_VIEW["surrogate_deck"])
                )
                surrogate = False
            self.pattern_label = QLabel(link)
            self.pattern_label.setTextFormat(Qt.TextFormat.RichText)
            self.pattern_label.setOpenExternalLinks(False)
            self.pattern_label.linkActivated.connect(self.identifier_activated)
            self.facts["pattern"] = self.pattern_label
        self.facts["count"] = self.count_label

        if surrogate:
            self.facts["surrogate"] = QLabel(DECK_VIEW["surrogate_deck"])

        self.licence_label = None
        if metadata.license:
            # Last on the line, so the first to give way
            self.licence_label = ElidedLabel(
                license_name(metadata.license), policy=QSizePolicy.Policy.Preferred
            )
            self.licence_label.setToolTip(licence_tooltip(metadata))
            self.facts["licence"] = self.licence_label

        self.fact_icons = {}
        for key, label in self.facts.items():
            item, self.fact_icons[key] = self._fact_item(label)
            row.addWidget(item)
        row.addStretch()
        return row

    @staticmethod
    def _fact_item(label: QLabel) -> tuple[QWidget, QLabel]:
        """label after a decorative icon, and the icon's label"""
        item = QWidget()
        layout = QHBoxLayout(item)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(units.SMALL_SPACING)
        icon = QLabel()
        icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(icon)
        layout.addWidget(label)
        return item, icon

    def _draw_fact_icons(self, on_banner: bool) -> None:
        """In the facts' own colour on the banner, the theme's off it"""
        size = self.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize)
        dpr = self.devicePixelRatioF()
        for key, label in self.fact_icons.items():
            icon = FACT_ICONS[key]()
            if on_banner:
                label.setPixmap(QPixmap.fromImage(tint_icon(icon, size, dpr, BANNER_SUBTEXT)))
            else:
                label.setPixmap(icon.pixmap(QSize(size, size), dpr))

    def _fact_labels(self) -> list[QLabel]:
        return list(self.facts.values())

    def _build_buy_button(self):
        """A button to the deck's first `buy` link, labelled with its title if it has one."""
        link = buy_link(self.deck.metadata)
        if link is None:
            return None
        url, title = link
        button = QPushButton(QIcon.fromTheme(BUY_ICON), title or DECK_VIEW["buy"])
        button.setToolTip(url)
        button.clicked.connect(lambda _checked=False: QDesktopServices.openUrl(QUrl(url)))
        return button

    def set_pane_action(self, action):
        """The details pane's toggle, at the end of the title row"""
        if self.pane_button is None:
            self.pane_button = QToolButton()
            self.pane_button.setAutoRaise(True)
            # Level with Buy, whose button is the taller
            self.title_row.addWidget(self.pane_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.pane_button.setDefaultAction(action)

    # -- banner -----------------------------------------------------------

    def _last_line(self):
        lines = [self.title_label, self.credits_label, self.count_label]
        return [line for line in lines if not line.isHidden()][-1]

    def banner_rect(self) -> QRect:
        if not (self.cover.path() or self._row_banner):
            return QRect()
        last = self._last_line()
        bottom = last.mapTo(self, QPoint(0, last.height())).y()
        return QRect(0, 0, self.width(), bottom + BANNER_PADDING)

    def paintEvent(self, event):
        rect = self.banner_rect()
        if not rect.isEmpty():
            painter = QPainter(self)
            if self.cover.path():
                self._banner.paint(painter, rect, self.cover.path(), self.devicePixelRatioF())
            else:
                paint_row_banner(painter, rect, self.deck, self.devicePixelRatioF())
            painter.end()
        super().paintEvent(event)

    def _apply_banner_text(self, on_banner: bool) -> None:
        """Light text while the lines sit on the banner, palette colours otherwise."""
        set_banner_text(self.title_label, on_banner, BANNER_TEXT, QPalette.ColorRole.WindowText)
        subtext = QPalette.ColorRole.PlaceholderText
        for label in (self.credits_label, *self._fact_labels()):
            set_banner_text(label, on_banner, BANNER_SUBTEXT, subtext)
        if on_banner and self.pattern_label is not None:
            palette = self.pattern_label.palette()
            palette.setColor(QPalette.ColorRole.Link, BANNER_TEXT)
            self.pattern_label.setPalette(palette)
        self._on_banner = on_banner
        self._draw_fact_icons(on_banner)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # A pixmap, unlike the text beside it, doesn't follow a change of theme
        redraw = (QEvent.Type.PaletteChange, QEvent.Type.StyleChange)
        if event.type() in redraw and self._on_banner is not None:
            self._draw_fact_icons(self._on_banner)
