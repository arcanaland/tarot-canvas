import json

import pytest

from tarot_canvas.ui.update_check import (
    RELEASE_PAGE,
    LatestRelease,
    parse_latest,
    parse_tag,
    parse_version,
    release_page,
    should_offer,
)


def github_body(tag: object = "v1.11.0") -> bytes:
    """Shaped as GitHub's latest-release reply, trimmed"""
    return json.dumps(
        {
            "url": "https://api.github.com/repos/arcanaland/tarot-canvas/releases/1",
            "html_url": "https://example.com/somewhere-else",
            "tag_name": tag,
            "name": "Tarot Canvas 1.11.0",
            "draft": False,
            "prerelease": False,
            "assets": [
                {
                    "name": "TarotCanvas.dmg",
                    "browser_download_url": "https://example.com/TarotCanvas.dmg",
                }
            ],
            "body": "notes",
        }
    ).encode()


def test_a_github_reply_names_its_tag_and_version() -> None:
    assert parse_latest(github_body()) == LatestRelease("v1.11.0", (1, 11, 0))


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"\xff\xfe",
        b"[]",
        b'"v1.11.0"',
        b"null",
        b"{}",
        github_body(None),
        github_body(1),
        github_body(["v1.11.0"]),
        json.dumps({"message": "API rate limit exceeded"}).encode(),
    ],
)
def test_a_reply_without_a_readable_tag_names_nothing(body: bytes) -> None:
    assert parse_latest(body) is None


@pytest.mark.parametrize(
    ("tag", "version"),
    [
        ("v1.11.0", (1, 11, 0)),
        ("v10.0.12", (10, 0, 12)),
        ("1.11.0", None),
        ("v1.11", None),
        ("v1.11.0-rc1", None),
        ("v1.11.0.1", None),
        ("v1.11.0\n", None),
        ("V1.11.0", None),
        ("v1.\u0661\u0661.0", None),
        ("", None),
    ],
)
def test_only_a_v_and_three_numbers_is_a_release_tag(
    tag: str, version: tuple[int, int, int] | None
) -> None:
    assert parse_tag(tag) == version
    expected = LatestRelease(tag, version) if version is not None else None
    assert parse_latest(github_body(tag)) == expected


@pytest.mark.parametrize(
    ("text", "version"),
    [
        ("1.10.1", (1, 10, 1)),
        ("v1.10.1", None),
        ("1.10.1.dev3", None),
        ("1.10", None),
    ],
)
def test_the_running_version_has_no_v(text: str, version: tuple[int, int, int] | None) -> None:
    assert parse_version(text) == version


@pytest.mark.parametrize(
    ("current", "offered"),
    [
        ((1, 10, 1), True),
        ((1, 9, 99), True),
        ((1, 11, 0), False),
        ((1, 11, 1), False),
        ((2, 0, 0), False),
        (None, False),
    ],
)
def test_only_a_newer_release_is_offered(
    current: tuple[int, int, int] | None, offered: bool
) -> None:
    assert should_offer(LatestRelease("v1.11.0", (1, 11, 0)), current, "") is offered


def test_a_skipped_tag_is_not_offered_but_a_later_one_is() -> None:
    current = (1, 10, 1)
    assert not should_offer(LatestRelease("v1.11.0", (1, 11, 0)), current, "v1.11.0")
    assert should_offer(LatestRelease("v1.11.1", (1, 11, 1)), current, "v1.11.0")


def test_the_release_page_is_built_from_the_tag_alone() -> None:
    assert release_page("v1.11.0") == RELEASE_PAGE.format(tag="v1.11.0")
    assert release_page("v1.11.0").endswith("/releases/tag/v1.11.0")


@pytest.mark.parametrize("tag", ["v1.11.0/../../evil", "v1.11.0?x=1", "../v1.11.0", "1.11.0"])
def test_no_release_page_is_built_from_anything_but_a_tag(tag: str) -> None:
    with pytest.raises(ValueError):
        release_page(tag)
