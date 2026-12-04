import pytest

from tarot_canvas.ui.strings import LICENSES, _and_terms, license_as_written, license_name

PUBLIC_DOMAIN = LICENSES["CC0-1.0 AND CC-PDM-1.0"]


@pytest.mark.parametrize(
    "written",
    [
        "CC0-1.0 AND CC-PDM-1.0",
        "CC-PDM-1.0 AND CC0-1.0",
        "  CC-PDM-1.0   AND  CC0-1.0 ",
        "CC-PDM-1.0\tAND\nCC0-1.0",
    ],
)
def test_and_terms_name_the_licence_in_any_order(written):
    assert license_name(written) == PUBLIC_DOMAIN


@pytest.mark.parametrize(("key", "name"), LICENSES.items())
def test_every_known_key_is_named(key, name):
    assert license_name(key) == name


@pytest.mark.parametrize(
    "written",
    [
        "cc0-1.0",
        "CC0-1.0 OR CC-PDM-1.0",
        "CC-PDM-1.0 OR CC0-1.0",
        "(CC0-1.0 AND CC-PDM-1.0)",
        "CC-PDM-1.0 AND CC0-1.0 WITH Some-exception",
        "CC0-1.0 AND",
        "CC0-1.0 and CC-PDM-1.0",
        "LicenseRef-Foo AND MIT",
        "Ask me first",
    ],
)
def test_anything_else_is_shown_as_written(written):
    assert license_name(written) == written
    assert license_as_written(written) is None


def test_no_licence_stays_none():
    assert license_name(None) is None
    assert license_as_written(None) is None


@pytest.mark.parametrize("key", LICENSES)
def test_every_key_is_a_plain_and_expression(key):
    """A key that isn't would never match a deck that orders its terms differently"""
    assert _and_terms(key)


def test_a_named_licence_is_also_given_as_written():
    assert license_as_written("CC-PDM-1.0 AND CC0-1.0") == "CC-PDM-1.0 AND CC0-1.0"
    assert license_as_written("MIT") is None
