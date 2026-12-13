"""The notes index as a list of notes."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt

from tarot_canvas.models import notes as notes_model
from tarot_canvas.models.deck_types import Card, CardImage, CardKind
from tarot_canvas.models.notes import Note
from tarot_canvas.ui.dates import relative_date_from_timestamp
from tarot_canvas.ui.library.notes.model import CardIdRole, NoteRole, NotesListModel
from tarot_canvas.ui.library.roles import BadgeRole, PreviewRole, SubtitleRole

FOOL = "major_arcana.00"
MAGICIAN = "major_arcana.01"


def note(tmp_path, card_id, title, body="", modified=1_700_000_000.0):
    card_dir = tmp_path / card_id
    card_dir.mkdir(parents=True, exist_ok=True)
    path = card_dir / f"{int(modified)}_{title.replace(' ', '_')}.md"
    path.write_text(f"# {title}\n\n{body}", encoding="utf-8")
    return Note(
        card_id=card_id,
        path=path,
        title=title,
        modified=modified,
        has_body=bool(body.strip()),
        first_line=title,
        first_line_is_heading=True,
    )


@pytest.fixture
def deck():
    names = {FOOL: "The Fool", MAGICIAN: "The Magician"}

    def find_card(card_id):
        if card_id not in names:
            return None
        return Card(
            canonical_id=card_id,
            kind=CardKind.MAJOR,
            display_name=names[card_id],
            images=(CardImage(f"/art/{card_id}.png", "raster"),),
        )

    return SimpleNamespace(find_card=find_card)


def ids(model):
    return [model.index(row, 0).data(CardIdRole) for row in range(model.rowCount())]


# -- the list ------------------------------------------------------------


def test_the_list_is_one_row_per_note_newest_first(tmp_path, deck):
    old = note(tmp_path, FOOL, "Old", modified=1_700_000_000.0)
    new = note(tmp_path, MAGICIAN, "New", modified=1_800_000_000.0)
    model = NotesListModel({FOOL: [old], MAGICIAN: [new]}, deck)

    assert model.rowCount() == 2
    assert model.index(0, 0).data(NoteRole) == new
    assert model.index(1, 0).data(NoteRole) == old


def test_a_note_under_an_unknown_card_is_still_listed(tmp_path, deck):
    stray = note(tmp_path, "not.a.card", "Stray")
    model = NotesListModel({"not.a.card": [stray]}, deck)

    assert model.rowCount() == 1
    assert model.index(0, 0).data(CardIdRole) == "not.a.card"


def test_a_row_says_which_card_it_hangs_on(tmp_path, deck):
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "One")]}, deck)

    assert "The Fool" in model.index(0, 0).data(SubtitleRole)


def test_an_unnamed_note_is_listed_by_its_opening_line(tmp_path, deck):
    (tmp_path / FOOL).mkdir()
    (tmp_path / FOOL / "1700000000.md").write_text("a leap into thin air\n", encoding="utf-8")
    model = NotesListModel(notes_model.scan(tmp_path), deck)

    assert model.index(0, 0).data() == "a leap into thin air"

    model.set_search("thin air")
    assert ids(model) == [FOOL]


@pytest.mark.parametrize(
    ("search", "expected"),
    [("magic", [MAGICIAN]), ("beginn", [FOOL])],
    ids=["card name", "note title"],
)
def test_search_matches_the_card_name_or_the_note_title(tmp_path, deck, search, expected):
    index = {
        FOOL: [note(tmp_path, FOOL, "Beginnings")],
        MAGICIAN: [note(tmp_path, MAGICIAN, "Two")],
    }
    model = NotesListModel(index, deck)
    model.set_search(search)

    assert ids(model) == expected


def test_notes_for_a_card_ignores_the_search(tmp_path, deck):
    index = {FOOL: [note(tmp_path, FOOL, "One")]}
    model = NotesListModel(index, deck)
    model.set_search("nothing here")

    assert [n.title for n in model.notes_for(FOOL)] == ["One"]
    assert model.notes_for(MAGICIAN) == []


# -- the preview line ----------------------------------------------------


def test_the_preview_is_the_first_line_of_prose(tmp_path, deck):
    body = "a leap into thin air\nand a second line\n"
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "Untitled", body=body)]}, deck)

    assert model.index(0, 0).data(PreviewRole) == "a leap into thin air"


def test_a_stub_has_a_blank_preview(tmp_path, deck):
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "Untitled")]}, deck)

    assert model.index(0, 0).data(PreviewRole) == ""


def test_a_body_match_becomes_the_preview_and_leaves_the_subtitle_alone(tmp_path, deck):
    body = "the opening line\na leap into thin air\n"
    index = {FOOL: [note(tmp_path, FOOL, "Untitled", body=body)]}
    model = NotesListModel(index, deck)
    subtitle = model.index(0, 0).data(SubtitleRole)

    model.set_search("thin air")

    row = model.index(0, 0)
    assert row.data(PreviewRole) == "a leap into thin air"
    assert row.data(SubtitleRole) == subtitle
    assert "The Fool" in subtitle


def test_a_title_match_previews_the_first_line(tmp_path, deck):
    index = {FOOL: [note(tmp_path, FOOL, "Beginnings", body="a leap\n")]}
    model = NotesListModel(index, deck)
    model.set_search("beginn")

    row = model.index(0, 0)
    assert row.data(PreviewRole) == "a leap"
    assert "The Fool" in row.data(SubtitleRole)


def test_the_preview_is_read_with_the_index_not_with_the_row(tmp_path, deck, monkeypatch):
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "One", body="a leap\n")]}, deck)

    def refuse(*_args):
        raise AssertionError("data() read a note from disk")

    monkeypatch.setattr(notes_model, "first_body_line", refuse)
    monkeypatch.setattr(notes_model, "_body_lines", refuse)

    assert model.index(0, 0).data(PreviewRole) == "a leap"


# -- a card's own list ---------------------------------------------------


def test_the_library_subtitle_is_the_card_and_the_date_is_a_badge(tmp_path, deck):
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "One")]}, deck)
    row = model.index(0, 0)
    date = relative_date_from_timestamp(1_700_000_000.0)

    assert row.data(SubtitleRole) == "The Fool"
    assert row.data(BadgeRole) == date
    assert row.data(Qt.ItemDataRole.ToolTipRole) == f"One\nThe Fool\n{date}"


def test_a_cards_own_list_has_no_subtitle_but_keeps_the_date(tmp_path, deck):
    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "One")]}, deck, card_in_subtitle=False)
    row = model.index(0, 0)
    date = relative_date_from_timestamp(1_700_000_000.0)

    assert row.data(SubtitleRole) is None
    assert row.data(BadgeRole) == date
    assert row.data(Qt.ItemDataRole.ToolTipRole) == f"One\n{date}"


def test_the_library_is_not_editable(tmp_path, deck):
    from PyQt6.QtCore import Qt

    model = NotesListModel({FOOL: [note(tmp_path, FOOL, "One")]}, deck)
    index = model.index(0, 0)

    assert not index.flags() & Qt.ItemFlag.ItemIsEditable
    with_signal = []
    model.renameRequested.connect(lambda *args: with_signal.append(args))
    assert model.setData(index, "Two") is False
    assert with_signal == []


def test_an_editable_list_edits_the_name_not_the_first_line(tmp_path, deck):
    from PyQt6.QtCore import Qt

    unnamed = note(tmp_path, FOOL, "ignored")._replace(title="", first_line="a line I wrote")
    path = unnamed.path.with_name("1700000000.md")
    unnamed.path.rename(path)
    model = NotesListModel({FOOL: [unnamed._replace(path=path)]}, deck, editable=True)
    index = model.index(0, 0)

    assert index.flags() & Qt.ItemFlag.ItemIsEditable
    assert index.data(Qt.ItemDataRole.DisplayRole) == "a line I wrote"
    assert index.data(Qt.ItemDataRole.EditRole) == ""


def test_setting_a_name_asks_the_owner_to_rename_and_changes_nothing(tmp_path, deck):
    one = note(tmp_path, FOOL, "One")
    model = NotesListModel({FOOL: [one]}, deck, editable=True)
    asked = []
    model.renameRequested.connect(lambda path, name: asked.append((path, name)))

    assert model.setData(model.index(0, 0), "Two") is False

    assert asked == [(str(one.path), "Two")]
    assert model.index(0, 0).data() == "One"


def test_a_stub_preview_stands_in_for_an_empty_body_and_is_blank_by_default(tmp_path, deck):
    index = {FOOL: [note(tmp_path, FOOL, "Stub"), note(tmp_path, FOOL, "Full", body="a leap\n")]}

    def previews(model):
        return {model.index(r, 0).data(): model.index(r, 0).data(PreviewRole) for r in range(2)}

    assert previews(NotesListModel(index, deck)) == {"Stub": "", "Full": "a leap"}
    assert previews(NotesListModel(index, deck, stub_preview="(empty)")) == {
        "Stub": "(empty)",
        "Full": "a leap",
    }


def test_a_row_is_found_by_its_path(tmp_path, deck):
    one = note(tmp_path, FOOL, "One", modified=1_700_000_000.0)
    two = note(tmp_path, FOOL, "Two", modified=1_800_000_000.0)
    model = NotesListModel({FOOL: [one, two]}, deck)

    assert model.index_for_path(str(one.path)).row() == 1
    assert not model.index_for_path(str(tmp_path / "gone.md")).isValid()
