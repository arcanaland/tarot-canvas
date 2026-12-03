from tarot_canvas.models import esoterica_registry
from tarot_canvas.ui.strings import ESOTERICA, label_for

# These render as the source wrote them, with no label above. A symbol's heading, if it
# has one, is the source's own.
UNLABELLED = {"text", "keywords", "x_subtitle", "name"}


def test_every_key_the_registry_knows_has_a_label_entry():
    """So a new registry row can't render unlabelled by accident"""
    registered = {
        spelling
        for slot, spellings, _ in esoterica_registry._ORDER
        for spelling in spellings
        if slot != esoterica_registry.SYMBOLS and spelling not in UNLABELLED
    }

    assert registered - ESOTERICA.keys() == set()


def test_an_unknown_key_has_no_label():
    assert label_for("x_nothing_registered") == ""


def test_the_two_spellings_share_a_label(monkeypatch):
    monkeypatch.setitem(ESOTERICA, "numerology", "N")
    monkeypatch.setitem(ESOTERICA, "x_numerology", "")

    assert label_for("x_numerology") == label_for("numerology") == "N"


def test_a_reversed_passage_is_labelled_after_its_upright():
    assert label_for("reversed.advice.fortune_telling") == "A Potential Future (Reversed)"


def test_a_reversed_passage_whose_upright_is_unlabelled_stays_hidden():
    assert label_for("reversed.x_marseille_image") == ""


def test_a_reversed_body_has_a_label_of_its_own():
    assert label_for("reversed.text") == "Reversed"


def test_a_reversed_passage_can_have_a_label_of_its_own(monkeypatch):
    monkeypatch.setitem(ESOTERICA, "reversed.advice.timing", "Own")

    assert label_for("reversed.advice.timing") == "Own"
