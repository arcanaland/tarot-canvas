from dataclasses import replace
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import QApplication, QFormLayout, QLabel

from tarot_canvas.models.arcana_backend import load_deck
from tarot_canvas.models.deck_types import Card, CardKind, DeckLink, DeckMetadata, DeckRelation
from tarot_canvas.models.esoterica import RWS, TDM
from tarot_canvas.settings import DECK_MAKERS_EXPANDED_KEY, get_settings
from tarot_canvas.ui import typography
from tarot_canvas.ui.library.decks import header as deck_header
from tarot_canvas.ui.library.decks.deck_metadata import sharing_key
from tarot_canvas.ui.library.decks.header import (
    DESCRIPTION_LINES,
    DeckHeader,
    DetailsForm,
    wrapped_height,
)
from tarot_canvas.ui.strings import DECK_VIEW
from tarot_canvas.ui.widgets.cover_banner import (
    BANNER_SCRIM_ALPHA,
    BANNER_SUBTEXT,
    BANNER_TEXT,
)
from tarot_canvas.ui.widgets.tag_chips import TagChips
from tests.unit.test_deck_metadata import REFERENCE_DECKS
from tests.unit.test_library_model import catalog_entry, fake_deck

FULL_METADATA = {
    "schema_version": "1.0",
    "name": "Rider-Waite-Smith Tarot",
    "version": "1.1",
    "artist": "Pamela Colman Smith",
    "license": "Public Domain",
    "attribution": "Original artwork by Pamela Colman Smith (1909).",
    "description": "The classic Rider-Waite-Smith tarot deck.",
    "publisher": "Original: US Games Systems",
    "website": "https://www.usgamesinc.com/rider-waite-tarot-card-deck.html",
    "tags": ("traditional", "classic"),
}


class StubDeck(SimpleNamespace):
    """A deck stub the surrogate row cache can hold weakly, keyed by identity as a deck is"""

    __hash__ = object.__hash__


def make_deck(surrogate=False, **overrides):
    """deck stub"""
    fields = dict(FULL_METADATA)
    fields.update(overrides)
    fields = {key: value for key, value in fields.items() if value is not None}
    cards = [
        Card(
            canonical_id=f"major_arcana.{i:02d}",
            kind=CardKind.MAJOR,
            display_name=f"{i:02d}",
            position=i,
        )
        for i in range(22)
    ]

    return StubDeck(
        root_path="/decks/rws",
        is_surrogate_deck=surrogate,
        metadata=DeckMetadata(**fields),
        cards=tuple(cards),
        cards_of_kind=lambda kind: [c for c in cards if c.kind is kind],
        find_card=lambda card_id: next((c for c in cards if c.canonical_id == card_id), None),
    )


@pytest.fixture(autouse=True)
def no_stored_disclosure():
    """Qt resolves the QSettings path once per process, so the file outlives a test."""
    get_settings().remove(DECK_MAKERS_EXPANDED_KEY)
    yield
    get_settings().remove(DECK_MAKERS_EXPANDED_KEY)


def shown(qtbot, deck=None, width=700):
    widget = DeckHeader(deck if deck is not None else make_deck())
    qtbot.addWidget(widget)
    widget.resize(width, 400)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def form(qtbot, deck=None, **kwargs):
    widget = DetailsForm(deck if deck is not None else make_deck(), **kwargs)
    qtbot.addWidget(widget)
    widget.resize(320, 1200)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


@pytest.fixture
def header(qtbot):
    return shown(qtbot)


def field_text(details, key):
    return details.labels[key].text()


def test_the_header_draws_title_credits_facts_and_description(header):
    assert header.title_label.text() == "Rider-Waite-Smith Tarot"
    assert header.credits_label.text() == "Pamela Colman Smith"
    assert list(header.facts) == ["count", "licence"]
    assert header.count_label.text() == DECK_VIEW["card_count"].format(count=22)
    assert header.licence_label.text() == "Public Domain"
    assert header.description_label.full_text == FULL_METADATA["description"]
    for line in (header.credits_label, header.count_label, header.description_label):
        assert line.isVisibleTo(header)


def test_a_licence_written_in_any_order_is_named_and_shown_as_written_on_hover(qtbot):
    written = "CC-PDM-1.0 AND CC0-1.0"
    widget = shown(qtbot, make_deck(license=written))
    assert widget.licence_label.text() == "Public Domain"
    assert widget.licence_label.toolTip().splitlines()[0] == written

    details = form(qtbot, make_deck(license=written))
    assert field_text(details, "license") == "Public Domain"
    assert details.labels["license"].toolTip() == written


def test_a_licence_shown_as_written_has_no_written_form_to_hover(qtbot):
    assert not form(qtbot, make_deck(license="Ask me first")).labels["license"].toolTip()


def test_each_line_hides_when_the_deck_has_nothing_for_it(qtbot):
    widget = shown(qtbot, make_deck(artist=None, description=None, license=None))
    assert not widget.credits_label.isVisibleTo(widget)
    assert not widget.description_label.isVisibleTo(widget)
    assert widget.licence_label is None
    assert widget.pattern_label is None
    assert list(widget.facts) == ["count"]


def test_the_pattern_fact_is_a_link_that_emits_its_identifier(qtbot):
    widget = shown(qtbot, make_deck(related=(DeckRelation("pattern", RWS),)))
    assert list(widget.facts) == ["pattern", "count", "licence"]
    assert f'href="{RWS}"' in widget.pattern_label.text()
    assert "Rider-Waite-Smith" in widget.pattern_label.text()
    with qtbot.waitSignal(widget.identifier_activated) as blocker:
        widget.pattern_label.linkActivated.emit(RWS)
    assert blocker.args == [RWS]


def test_a_surrogate_decks_pattern_carries_the_mark(qtbot):
    widget = shown(qtbot, make_deck(surrogate=True, related=(DeckRelation("pattern", RWS),)))
    assert list(widget.facts) == ["pattern", "count", "licence"]
    assert widget.pattern_label.text().endswith(f"</a> ({DECK_VIEW['surrogate_deck']})")


def test_a_surrogate_deck_with_no_pattern_has_the_mark_as_a_fact(qtbot):
    widget = shown(qtbot, make_deck(surrogate=True))
    assert list(widget.facts) == ["count", "surrogate", "licence"]
    assert not widget.fact_icons["surrogate"].pixmap().isNull()


def test_each_fact_follows_its_own_icon_with_no_separator_between(qtbot):
    widget = shown(qtbot, make_deck(related=(DeckRelation("pattern", RWS),)))
    assert list(widget.fact_icons) == list(widget.facts)
    for key, label in widget.facts.items():
        icon = widget.fact_icons[key]
        assert icon.parent() is label.parent()
        assert icon.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert not icon.accessibleName()
        assert icon.x() < label.x()
    texts = [label.text() for label in widget.findChildren(QLabel)]
    assert not any(text.strip() in ("·", "•") for text in texts)


def test_an_unknown_pattern_is_not_a_fact(qtbot):
    widget = shown(qtbot, make_deck(related=(DeckRelation("pattern", "me/pattern/p"),)))
    assert widget.pattern_label is None


def test_the_licence_tooltip_says_what_is_passed_on(qtbot):
    widget = shown(qtbot, make_deck(redistribution="full", derivation="surrogate"))
    tip = widget.licence_label.toolTip()
    assert DECK_VIEW[sharing_key("redistribution", "full")] in tip
    assert DECK_VIEW[sharing_key("derivation", "surrogate")] in tip
    assert FULL_METADATA["attribution"] in tip


def test_a_long_description_is_cut_to_three_lines(qtbot):
    prose = "A faithful reproduction of the traditional Tarot de Marseille. " * 12
    widget = shown(qtbot, make_deck(description=prose))
    label = widget.description_label
    lines = label.text().split("\n")
    assert len(lines) == DESCRIPTION_LINES
    assert lines[-1].endswith("…")
    assert label.full_text == prose.strip()


def test_a_short_description_is_drawn_whole(header):
    assert header.description_label.text() == FULL_METADATA["description"]


def test_the_description_sits_below_the_banner_in_palette_colours(qtbot, minimal_deck):
    deck = SimpleNamespace(
        **{
            name: getattr(minimal_deck, name)
            for name in ("root_path", "cards", "find_card", "cards_of_kind")
        },
        is_surrogate_deck=False,
        metadata=replace(minimal_deck.metadata, description="What this deck is."),
    )
    widget = shown(qtbot, deck)
    label = widget.description_label
    assert not widget.banner_rect().isEmpty()
    assert label.mapTo(widget, QPoint(0, 0)).y() > widget.banner_rect().bottom()
    assert label.palette().color(label.foregroundRole()) != BANNER_SUBTEXT


def longest_reference_name():
    names = ["CBD Tarot de Marseille"]
    for toml in REFERENCE_DECKS:
        try:
            names.append(load_deck(str(toml.parent)).metadata.name)
        except Exception:
            continue
    return max(names, key=len)


def test_the_header_asks_for_no_more_width_than_its_title_row(qtbot):
    prose = "A long description that would hold the header open if it could. " * 6
    widget = shown(
        qtbot,
        make_deck(
            name=longest_reference_name(),
            artist="Nicolas Conver, restored by Yoav Ben-Dov, packaged by someone else",
            description=prose,
            related=(DeckRelation("pattern", RWS),),
            links=(DeckLink("buy", "https://example.com/shop"),),
        ),
    )
    assert widget.minimumSizeHint().width() < 400


def test_the_details_carry_the_metadata(qtbot):
    details = form(qtbot)
    assert field_text(details, "description") == FULL_METADATA["description"]
    assert field_text(details, "version") == "1.1"
    assert field_text(details, "license") == "Public Domain"
    assert field_text(details, "attribution") == FULL_METADATA["attribution"]
    assert details.paths["license"] == ("deck", "license")


def test_absent_fields_are_omitted_rather_than_shown_empty(qtbot):
    details = form(qtbot, make_deck(publisher=None, tags=None, website=None))
    assert "publisher" not in details.labels
    assert "tags" not in details.labels
    assert "license" in details.labels


def test_the_website_is_a_link_only_when_it_is_a_url(qtbot):
    website = form(qtbot).labels["website"]
    assert website.openExternalLinks()
    assert 'href="https://www.usgamesinc.com' in website.text()

    plain = form(qtbot, make_deck(website="usgamesinc.com"))
    assert plain.labels["website"].text() == "usgamesinc.com"
    assert not plain.labels["website"].openExternalLinks()


def test_the_licence_links_to_a_web_rights_status(qtbot):
    address = "https://rightsstatements.org/vocab/NoC-US/1.0/"
    licence = form(qtbot, make_deck(rights_status=address)).labels["license"]
    assert f'href="{address}"' in licence.text()
    assert licence.openExternalLinks()
    assert "<a" not in form(qtbot).labels["license"].text()


def test_the_deck_makers_group_starts_collapsed_and_remembers(qtbot):
    first = form(qtbot)
    assert not first.makers_expanded()
    assert not first.labels["version"].isVisibleTo(first)
    assert first.labels["license"].isVisibleTo(first)

    first.set_makers_expanded(True)
    assert first.labels["version"].isVisibleTo(first)
    assert first.makers_button.arrowType() == Qt.ArrowType.DownArrow
    assert get_settings().value(DECK_MAKERS_EXPANDED_KEY, False, type=bool)

    second = form(qtbot)
    assert second.makers_expanded()
    assert second.labels["version"].isVisibleTo(second)


def test_a_buy_link_is_a_button_even_when_collapsed(qtbot, monkeypatch):
    opened = []
    monkeypatch.setattr(
        deck_header.QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )
    links = (
        DeckLink("homepage", "https://ascii-tarot.com"),
        DeckLink("buy", "https://kathrynisabelle.com/shop"),
    )
    widget = shown(qtbot, make_deck(links=links))
    assert widget.buy_button.isVisibleTo(widget)
    assert widget.buy_button.text() == DECK_VIEW["buy"]

    qtbot.mouseClick(widget.buy_button, Qt.MouseButton.LeftButton)
    assert opened == ["https://kathrynisabelle.com/shop"]


def test_the_buy_button_carries_the_links_title(qtbot):
    links = (DeckLink("buy", "https://example.com/shop", "Buy from the artist"),)
    widget = shown(qtbot, make_deck(links=links))
    assert widget.buy_button.text() == "Buy from the artist"


def test_no_buy_link_no_button(header):
    assert header.buy_button is None


def test_link_rows_are_links_with_escaped_addresses(qtbot):
    links = (DeckLink("homepage", 'https://example.com/"><b>x'),)
    details = form(qtbot, make_deck(links=links))
    row = details.labels["links.homepage"]
    assert row.openExternalLinks()
    assert 'href="https://example.com/&quot;&gt;&lt;b&gt;x"' in row.text()
    assert "<b>" not in row.text()


def test_tags_are_chips_rather_than_a_comma_joined_sentence(qtbot):
    """The one multi-valued field in the form; a sentence read as prose it is not."""
    chips = form(qtbot).labels["tags"]
    assert isinstance(chips, TagChips)
    assert chips.tags == ("traditional", "classic")
    assert chips.height() >= chips.chip_height()


def test_a_minimal_deck_builds_a_header(qtbot, minimal_deck):
    """A deck.toml with only the required keys must not raise."""
    widget = shown(qtbot, minimal_deck)
    assert widget.title_label.text() == "Minimal Test Deck"
    assert widget.count_label.text() == DECK_VIEW["card_count"].format(count=2)
    assert not widget.credits_label.isVisibleTo(widget)


def test_the_banner_needs_a_cover_and_reaches_the_last_line(qtbot, header, minimal_deck):
    """The fixture deck has real card art; the stub's cards carry no image."""
    assert header.banner_rect().isEmpty()

    with_cover = shown(qtbot, minimal_deck)
    rect = with_cover.banner_rect()
    assert not rect.isEmpty()
    count = with_cover.count_label
    assert rect.bottom() >= count.mapTo(with_cover, QPoint(0, count.height())).y()


def test_the_banner_guarantees_a_contrast_floor():
    def relative_luminance(colour):
        channels = [
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in (colour.redF(), colour.greenF(), colour.blueF())
        ]
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    def contrast_ratio(one, two):
        lighter, darker = sorted((relative_luminance(one), relative_luminance(two)), reverse=True)
        return (lighter + 0.05) / (darker + 0.05)

    brightest = QColor(*(3 * [255 - BANNER_SCRIM_ALPHA]))
    assert contrast_ratio(BANNER_TEXT, brightest) >= 4.5
    assert contrast_ratio(QColor(BANNER_SUBTEXT.rgb()), brightest) >= 4.5


def test_wrapped_height_grows_with_the_text(qapp):
    font = QApplication.font()
    prose = "wrapping prose " * 20
    assert wrapped_height("", font, 400) == 0
    assert wrapped_height("x", font, 0) == 0
    assert wrapped_height(prose, font, 200) > wrapped_height(prose, font, 600)


def test_an_artless_decks_cover_is_a_well_with_no_text_level_with_the_title(header):
    cover, title = header.cover, header.title_label

    assert cover.empty
    assert cover.text() == ""
    assert cover.accessibleDescription() == DECK_VIEW["no_cover"]
    top = cover.mapTo(header, QPoint(0, 0)).y()
    assert top == title.mapTo(header, QPoint(0, 0)).y()


INSTALLED = "land.arcana/deck/installed"
CATALOGUED = "land.arcana/deck/aquatic-tarot"
ELSEWHERE = "land.arcana/deck/elsewhere"


def linked_form(qtbot):
    related = (
        DeckRelation("pattern", RWS),
        DeckRelation("companion", INSTALLED),
        DeckRelation("expands", CATALOGUED),
        DeckRelation("surrogate_for", ELSEWHERE),
        DeckRelation("x-about", "land.arcana/esoterica/golden-dawn"),
    )
    return form(
        qtbot,
        make_deck(related=related, identifier="land.arcana/deck/rws"),
        decks=[fake_deck("Installed", identifier=INSTALLED)],
        entries=[catalog_entry("aquatic-tarot")],
    )


def test_pattern_and_held_deck_identifiers_are_links_that_emit_them(qtbot):
    details = linked_form(qtbot)
    for key, identifier in (
        ("pattern", RWS),
        ("related.1", INSTALLED),
        ("related.2", CATALOGUED),
    ):
        field = details.labels[key]
        assert f'href="{identifier}"' in field.text()
        assert not field.openExternalLinks()
        with qtbot.waitSignal(details.identifier_activated) as blocker:
            field.linkActivated.emit(identifier)
        assert blocker.args == [identifier]


def test_an_identifier_the_app_cannot_open_is_copyable_text(qtbot):
    details = linked_form(qtbot)
    for key in ("related.3", "related.4", "identifier"):
        field = details.labels[key]
        assert "<a" not in field.text()
        assert field.textFormat() == Qt.TextFormat.PlainText
        assert field.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu


def test_a_marseille_deck_notes_its_swap_in_the_value_column_under_the_pattern(qtbot):
    details = form(qtbot, make_deck(related=(DeckRelation("pattern", TDM),)))
    note = details.reseat_note
    assert note.text() == DECK_VIEW["reseat_note"]
    row, role = details.form.getWidgetPosition(note)
    assert role == QFormLayout.ItemRole.FieldRole
    pattern_row, _ = details.form.getWidgetPosition(details.labels["pattern"])
    assert row == pattern_row + 1
    assert details.form.itemAt(row, QFormLayout.ItemRole.LabelRole) is None


def test_a_rider_waite_smith_deck_has_no_reseat_note(qtbot):
    assert linked_form(qtbot).reseat_note is None


def test_hiding_the_description_takes_its_gap_and_a_deck_without_one_stays_bare(qtbot):
    widget = shown(qtbot, make_deck())
    tall = widget.text_container.sizeHint().height()
    widget.set_description_shown(False)
    assert not widget.description_label.isVisibleTo(widget)
    assert widget.text_container.sizeHint().height() < tall
    widget.set_description_shown(True)
    assert widget.description_label.isVisibleTo(widget)

    bare = shown(qtbot, make_deck(description=None))
    bare.set_description_shown(True)
    assert not bare.description_label.isVisibleTo(bare)


def test_groups_are_headed_and_deck_text_is_drawn_as_written(qtbot):
    details = linked_form(qtbot)
    assert list(details.headings) == ["rights", "related", "makers"]
    assert details.headings["rights"].text() == DECK_VIEW["section.rights"]
    assert details.headings["rights"].textFormat() == Qt.TextFormat.PlainText
    assert details.headings["makers"].text() == DECK_VIEW["section.makers"]
    assert details.labels["redistribution"].textFormat() == Qt.TextFormat.PlainText
    assert details.paths["related.1"] == ("deck", "related", 1)


def test_buy_and_the_pane_toggle_share_a_centre_line(qtbot):
    widget = shown(qtbot, make_deck(links=(DeckLink("buy", "https://example.com/shop"),)))
    widget.set_pane_action(QAction("Details", widget))
    qtbot.wait(10)
    buy = widget.buy_button.geometry().center().y()
    toggle = widget.pane_button.geometry().center().y()
    assert abs(buy - toggle) <= 1


def is_fixed(label):
    return label.font() == typography.font(typography.Role.BODY, fixed=True)


def test_an_identifier_drawn_as_declared_is_monospace_and_a_name_is_not(qtbot):
    details = linked_form(qtbot)
    for key in ("identifier", "related.3", "related.4"):
        assert is_fixed(details.labels[key]), key
    for key in ("pattern", "related.1", "related.2", "license"):
        assert not is_fixed(details.labels[key]), key


def test_a_pattern_the_app_does_not_know_is_monospace(qtbot):
    near_miss = "land.arcana/pattern/marseile"
    details = form(qtbot, make_deck(related=(DeckRelation("pattern", near_miss),)))
    field = details.labels["pattern"]
    assert field.text() == near_miss
    assert "<a" not in field.text()
    assert is_fixed(field)
