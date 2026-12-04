from pathlib import Path

import pytest
import tomlkit

from tarot_canvas.models.arcana_backend import load_deck
from tarot_canvas.models.deck_types import (
    DeckCardSize,
    DeckLink,
    DeckMetadata,
    DeckOrigin,
    DeckProductId,
    DeckRelation,
)
from tarot_canvas.models.esoterica import RWS, TDM
from tarot_canvas.ui.dates import format_date
from tarot_canvas.ui.library.decks.deck_metadata import (
    ABOUT,
    ALL_FIELDS,
    MAKERS,
    RELATED,
    RIGHTS,
    buy_link,
    detail_sections,
    format_value,
    licence_tooltip,
    reseat_note,
    row_identifier,
    sharing_key,
)
from tarot_canvas.ui.strings import DECK_VIEW
from tests.unit.test_library_model import catalog_entry, fake_deck

UNSTATED = DECK_VIEW["sharing.unstated"]

EXAMPLE_TAROT_LINKS = (
    DeckLink("homepage", "https://example-tarot.com"),
    DeckLink("artist", "https://example.org"),
    DeckLink("buy", "https://example.com/shop"),
    DeckLink("source", "https://github.com/example/example-tarot"),
)


def sections(name="N", decks=(), entries=(), **fields):
    return detail_sections(DeckMetadata(name=name, **fields), decks, entries)


def rows(name="N", **fields):
    """Every row but the two sharing ones, which every deck has, as (label, text, key)."""
    return [
        row[:3]
        for section in sections(name, **fields)
        for row in section.rows
        if row.key not in ("redistribution", "derivation")
    ]


def keys(name="N", **fields):
    return [key for _, _, key in rows(name, **fields)]


def group_keys(group, **fields):
    found = [section for section in sections(**fields) if section.key == group]
    return [row.key for row in found[0].rows] if found else []


def section_keys(name="N", **fields):
    return [section.key for section in sections(name, **fields)]


def test_the_minimal_deck_leaves_its_optional_fields_empty(minimal_deck):
    metadata = minimal_deck.metadata
    assert metadata.name == "Minimal Test Deck"
    assert metadata.version == "1.0.0"
    for field in (
        "artist",
        "license",
        "attribution",
        "publisher",
        "website",
        "created_date",
        "updated_date",
    ):
        assert getattr(metadata, field) is None, field
    assert metadata.schema_version == "2.0"
    assert metadata.tags == ()


def test_format_value_renders_scalars_and_lists():
    assert format_value("CC0") == "CC0"
    assert format_value(["a", "b"]) == "a, b"
    assert format_value(0.569) == "0.569"
    assert format_value(True) == "Yes"


def test_format_value_drops_empties_and_sub_tables():
    assert format_value(None) is None
    assert format_value("   ") is None
    assert format_value([]) is None
    assert format_value({"cards": ["major_arcana.00"]}) is None


def test_a_bare_deck_shows_only_its_rights_unstated():
    (rights,) = sections()
    assert rights.key == "rights"
    assert rights.rows == [
        (DECK_VIEW["field.redistribution"], UNSTATED, "redistribution", ("deck", "redistribution")),
        (DECK_VIEW["field.derivation"], UNSTATED, "derivation", ("deck", "derivation")),
    ]


def test_each_sharing_term_reads_right_for_its_row():
    for term in ("full", "surrogate", "none", "unstated"):
        shown = {
            row.key: row.text
            for section in sections(redistribution=term, derivation=term)
            for row in section.rows
        }
        assert shown["redistribution"] == DECK_VIEW[sharing_key("redistribution", term)]
        assert shown["derivation"] == DECK_VIEW[sharing_key("derivation", term)]


def test_derivation_has_its_own_wording_where_redistributions_would_misread():
    for term in ("full", "surrogate"):
        assert sharing_key("redistribution", term) != sharing_key("derivation", term)
    for term in ("none", "unstated"):
        assert sharing_key("redistribution", term) == sharing_key("derivation", term)
    assert sharing_key("derivation", "unstated") == "sharing.unstated"


def test_each_pip_style_has_its_own_label_and_unstated_hides_the_row():
    for style in ("scenic", "emblematic"):
        assert rows(pips=style) == [(DECK_VIEW["field.pips"], DECK_VIEW[f"pips.{style}"], "pips")]
    assert rows(pips="unstated") == []


def test_every_group_with_a_value_shows_in_order():
    shown = section_keys(
        description="d",
        license="CC0-1.0",
        related=(DeckRelation("companion", "x/deck/other"),),
        version="1",
    )
    assert shown == [ABOUT, RIGHTS, RELATED, MAKERS]
    headed = {section.key: section.label for section in sections(description="d", version="1")}
    assert headed[ABOUT] is None
    assert headed[RIGHTS] == DECK_VIEW["section.rights"]
    assert headed[MAKERS] == DECK_VIEW["section.makers"]


EVERY_FIELD = {
    "description": "d",
    "creator": "c",
    "publisher": "p",
    "published_date": "1909",
    "related": (DeckRelation("pattern", RWS),),
    "card_size_mm": DeckCardSize(70, 120),
    "product_ids": (DeckProductId("isbn", "978-0"),),
    "tags": ("t",),
    "website": "https://w.example",
    "links": (
        DeckLink("homepage", "https://h.example"),
        DeckLink("artist", "https://a.example"),
        DeckLink("buy", "https://b.example"),
        DeckLink("source", "https://s.example"),
    ),
    "license": "MIT",
    "copyright": "(c)",
    "attribution": "by",
    "identifier": "x/deck/x",
    "version": "1",
    "schema_version": "2.0",
    "packager": "pk",
    "pips": "scenic",
    "artwork_language": ("en",),
    "origin": (DeckOrigin("iptc-dst", "digitalCapture"),),
    "default_language": "en",
    "metadata_language": "en",
    "license_files": ("LICENSE",),
    "created_date": "2020-01-01",
    "updated_date": "2021-01-01",
    "rights_status": "public domain in the US",
    "artist": "A",
}


def test_each_group_holds_its_fields_in_order():
    assert group_keys(ABOUT, **EVERY_FIELD) == [
        "description",
        "creator",
        "publisher",
        "published_date",
        "pattern",
        "card_size_mm",
        "product_ids",
        "tags",
        "website",
        "links.homepage",
        "links.artist",
        "links.buy",
        "links.source",
    ]
    assert group_keys(RIGHTS, **EVERY_FIELD) == [
        "license",
        "redistribution",
        "derivation",
        "copyright",
        "attribution",
    ]
    assert group_keys(MAKERS, **EVERY_FIELD) == [
        "identifier",
        "version",
        "schema_version",
        "packager",
        "pips",
        "artwork_language",
        "origin",
        "default_language",
        "metadata_language",
        "license_files",
        "created_date",
        "updated_date",
        "rights_status",
    ]
    assert RELATED not in section_keys(**EVERY_FIELD)


def test_a_web_rights_status_is_in_rights_and_any_other_is_for_deck_makers():
    address = "https://rightsstatements.org/vocab/NoC-US/1.0/"
    assert "rights_status" in group_keys(RIGHTS, rights_status=address)
    assert "rights_status" not in group_keys(MAKERS, rights_status=address)
    assert "rights_status" in group_keys(MAKERS, rights_status="public domain")
    assert "rights_status" not in group_keys(RIGHTS, rights_status="public domain")
    # With a licence to name, the address is that row's link rather than a row
    assert "rights_status" not in keys(rights_status=address, license="MIT")


def test_the_licence_tooltip_says_what_is_passed_on_and_the_credit():
    tip = licence_tooltip(
        DeckMetadata(name="N", redistribution="full", derivation="none", attribution="By A")
    )
    assert DECK_VIEW[sharing_key("redistribution", "full")] in tip
    assert DECK_VIEW[sharing_key("derivation", "none")] in tip
    assert tip.endswith("By A")
    assert not licence_tooltip(DeckMetadata(name="N")).endswith("\n")


def test_the_licence_tooltip_leads_with_the_licence_as_written_when_it_is_named():
    named = licence_tooltip(DeckMetadata(name="N", license="CC-PDM-1.0 AND CC0-1.0"))
    assert named.splitlines()[0] == "CC-PDM-1.0 AND CC0-1.0"
    unnamed = licence_tooltip(DeckMetadata(name="N", license="Ask me first"))
    assert "Ask me first" not in unnamed


def test_the_rows_follow_the_declared_order():
    fields = {
        "attribution": "Pamela Colman Smith",
        "license": "CC0",
        "name": "Rider-Waite-Smith",
    }
    assert [label for label, _, _ in rows(**fields)] == ["License", "Attribution"]


def test_detail_rows_omit_what_the_collapsed_rows_already_show():
    assert keys(name="N", artist="A") == []


def test_the_description_leads_the_form_and_the_version_is_for_deck_makers():
    assert keys(version="1.1", description="d") == ["description", "version"]
    assert section_keys(version="1.1", description="d") == [ABOUT, RIGHTS, MAKERS]
    assert sections(description="d")[0].label is None


def test_dates_are_rendered_in_the_readers_locale():
    shown = {key: value for _, value, key in rows(created_date="1909-12-01")}
    assert shown["created_date"] != "1909-12-01"
    assert "1909" in shown["created_date"]
    assert "December" in shown["created_date"] or "12" in shown["created_date"]


def test_a_date_qt_cannot_parse_is_passed_through_as_written(qapp):
    assert format_date("1909") == "1909"
    assert format_date("sometime in 1909") == "sometime in 1909"
    assert format_date("2025-05-04") != "2025-05-04"


def test_the_formatted_date_carries_no_weekday(qapp):
    assert "day," not in format_date("1909-12-01")


def test_the_deck_section_shows_its_values_as_declared():
    shown = {
        key: text
        for _, text, key in rows(
            card_size_mm=DeckCardSize(70, 120.5),
            artwork_language=("en", "fr"),
            origin=(DeckOrigin("x-vocab", "hand-drawn"), DeckOrigin("other", "ink")),
            product_ids=(DeckProductId("isbn", "978-0"),),
        )
    }
    assert shown["card_size_mm"] == DECK_VIEW["card_size"].format(width="70", height="120.5")
    assert shown["artwork_language"] == "en, fr"
    assert shown["origin"] == "x-vocab: hand-drawn\nother: ink"
    assert shown["product_ids"] == "isbn: 978-0"


def test_deck_makers_see_the_identifier_and_languages_raw():
    shown = rows(
        identifier="org.example/deck/x",
        default_language="en-GB",
        metadata_language="fr",
        license_files=("LICENSE", "NOTICE"),
    )
    assert [(key, text) for _, text, key in shown] == [
        ("identifier", "org.example/deck/x"),
        ("default_language", "en-GB"),
        ("metadata_language", "fr"),
        ("license_files", "LICENSE, NOTICE"),
    ]


def test_a_known_pattern_is_named_and_an_unknown_one_shown_as_declared():
    assert rows(related=(DeckRelation("pattern", RWS),)) == [
        (DECK_VIEW["field.pattern"], "Rider-Waite-Smith", "pattern")
    ]
    assert [text for _, text, _ in rows(related=(DeckRelation("pattern", "me/pattern/p"),))] == [
        "me/pattern/p"
    ]


def test_related_keeps_declared_order_and_leaves_out_the_pattern():
    related = (
        DeckRelation("x-sibling", "x/deck/b"),
        DeckRelation("pattern", RWS),
        DeckRelation("companion", "x/deck/a"),
    )
    metadata = DeckMetadata(name="N", related=related)
    (section,) = (s for s in detail_sections(metadata) if s.key == RELATED)
    assert [(row.label, row.text) for row in section.rows] == [
        ("x-sibling", "x/deck/b"),
        (DECK_VIEW["rel.companion"], "x/deck/a"),
    ]
    assert [row.path for row in section.rows] == [("deck", "related", 0), ("deck", "related", 2)]
    assert [row_identifier(metadata, row.key) for row in section.rows] == [
        "x/deck/b",
        "x/deck/a",
    ]


def test_a_related_row_is_its_title_then_the_decks_name_then_the_identifier():
    related = (
        DeckRelation("companion", "land.arcana/deck/installed", "Titled"),
        DeckRelation("companion", "land.arcana/deck/installed"),
        DeckRelation("expands", "land.arcana/deck/aquatic-tarot"),
        DeckRelation("surrogate_for", "land.arcana/deck/elsewhere"),
    )
    shown = sections(
        related=related,
        decks=[fake_deck("Installed Deck", identifier="land.arcana/deck/installed")],
        entries=[catalog_entry("aquatic-tarot")],
    )
    (section,) = (s for s in shown if s.key == RELATED)
    assert [row.text for row in section.rows] == [
        "Titled",
        "Installed Deck",
        "Aquatic Tarot",
        "land.arcana/deck/elsewhere",
    ]


def patterned(pattern):
    return DeckMetadata(name="N", related=(DeckRelation("pattern", pattern),))


def test_only_a_marseille_deck_has_the_reseat_note():
    assert reseat_note(patterned(TDM)) == DECK_VIEW["reseat_note"]
    assert reseat_note(patterned(RWS)) is None
    assert reseat_note(patterned("land.arcana/pattern/thoth")) is None
    assert reseat_note(DeckMetadata(name="N")) is None


def test_every_declared_field_has_a_human_label():
    assert all(label and label != key for key, label in ALL_FIELDS)


def test_each_link_rel_is_a_row_showing_its_address():
    shown = rows(license="MIT", links=EXAMPLE_TAROT_LINKS, published_date="2020")
    assert [(label, text) for label, text, _ in shown] == [
        ("Published", "2020"),
        ("Homepage", "example-tarot.com"),
        ("Artist", "example.org"),
        ("Buy", "example.com/shop"),
        ("Source", "github.com/example/example-tarot"),
        ("License", "MIT"),
    ]


def test_links_sharing_a_rel_share_a_row():
    links = (
        DeckLink("buy", "https://a.example"),
        DeckLink("buy", "https://b.example/"),
    )
    assert rows(links=links) == [("Buy", "a.example\nb.example", "links.buy")]


def test_a_publisher_link_joins_the_publisher_row():
    fields = {
        "publisher": "Example Press",
        "links": (DeckLink("publisher", "https://example.com"),),
    }
    assert rows(**fields) == [("Publisher", "Example Press\nexample.com", "publisher")]


def test_an_unregistered_rel_is_not_a_row():
    links = (
        DeckLink("x-shop", "https://example.com/x"),
        DeckLink("buy", "https://example.com/shop"),
    )
    assert [key for _, _, key in rows(links=links)] == ["links.buy"]


def test_the_buy_link_is_the_first_declared():
    links = (
        DeckLink("homepage", "https://h.example"),
        DeckLink("buy", "https://one.example", "Buy from the artist"),
        DeckLink("buy", "https://two.example"),
    )
    assert buy_link(DeckMetadata(name="N", links=links)) == (
        "https://one.example",
        "Buy from the artist",
    )
    assert buy_link(DeckMetadata(name="N")) is None


REFERENCE_DECKS = [
    toml
    for checkout in ("reference-decks", "reference-decks-rws")
    for toml in sorted((Path(__file__).parents[3] / checkout).glob("**/deck.toml"))
]


def holds(table, path):
    """Whether deck.toml has `path`: table keys, then a link's rel or a related index."""
    node = table
    for segment in path:
        if isinstance(node, list):
            if isinstance(segment, int):
                if segment >= len(node):
                    return False
                node = node[segment]
                continue
            matches = [item for item in node if item.get("rel") == segment]
            if not matches:
                return False
            node = matches[0]
        elif segment in node:
            node = node[segment]
        else:
            return False
    return True


@pytest.mark.skipif(not REFERENCE_DECKS, reason="no reference-decks checkout beside this one")
@pytest.mark.parametrize("toml", REFERENCE_DECKS, ids=lambda path: path.parent.name)
def test_every_rows_key_path_is_in_the_decks_toml(toml):
    try:
        deck = load_deck(str(toml.parent))
    except Exception:
        pytest.skip("libarcana does not load it")
    document = tomlkit.parse(toml.read_text())
    for section in detail_sections(deck.metadata):
        for row in section.rows:
            if row.key in ("redistribution", "derivation", "pips") and not holds(
                document, row.path
            ):
                # shown when unstated, by default
                assert getattr(deck.metadata, row.key) == "unstated", row
                continue
            assert holds(document, row.path), row
