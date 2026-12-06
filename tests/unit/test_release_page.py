import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from tarot_canvas.ui.metainfo import AboutData, Release, parse_metainfo

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "release_page.py"
APPDATA = ROOT / "tarot_canvas" / "resources" / "land.arcana.TarotCanvas.appdata.xml"

DMG = "tarot-canvas-macos-arm64.dmg"
EXE = "tarot-canvas-windows-x64.exe"

TEMPLATE = """
body = '''
$notes

## Get it
$downloads

Changes: $compare_url
'''

[[download]]
asset = "tarot-canvas-macos-arm64.dmg"
row = "- Mac: [$name]($url)"

[[download]]
asset = "tarot-canvas-windows-x64.exe"
row = "- Windows: [$name]($url)"
"""


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_page", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolve string annotations through sys.modules
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def page() -> Iterator[ModuleType]:
    module = _load_script()
    yield module
    del sys.modules["release_page"]


@pytest.fixture(scope="module")
def about() -> AboutData:
    return parse_metainfo(APPDATA.read_text(encoding="utf-8"))


@pytest.fixture
def template(page: ModuleType, tmp_path: Path) -> object:
    path = tmp_path / "page.toml"
    path.write_text(TEMPLATE, encoding="utf-8")
    return page.load_template(path)


def _versions() -> list[str]:
    return [r.version for r in parse_metainfo(APPDATA.read_text(encoding="utf-8")).releases]


def _about(*releases: Release) -> AboutData:
    return AboutData(releases=releases)


@pytest.mark.parametrize("version", _versions())
def test_every_release_renders_without_markup(
    page: ModuleType, template: object, about: AboutData, version: str
) -> None:
    body = page.render_body(template, about, version, [DMG])
    notes = body.split("## Get it")[0]
    assert notes.strip()
    assert "<" not in body


def test_notes_become_markdown(page: ModuleType, about: AboutData) -> None:
    (release,) = (r for r in about.releases if r.version == "1.10.1")
    notes = page.notes_markdown(release.description)
    assert "*The Pictorial Key to the Tarot*" in notes
    assert sum(line.startswith("- ") for line in notes.splitlines()) == 3
    assert notes.startswith("This version focuses on improvements to esoterica.\n\n- ")


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("<p>one\n   two</p><p>three</p>", "one two\n\nthree"),
        ("<ol><li>a</li><li>b</li></ol>", "1. a\n1. b"),
        ("<p>run <code>just  test</code></p>", "run `just test`"),
        ("<p>a <code>x`y</code></p>", "a ``x`y``"),
        ("<p>an<em> aside </em>here</p>", "an *aside* here"),
        ("<p>x_marseille_image * 2</p>", r"x\_marseille\_image \* 2"),
        ("<p>a &lt;b&gt; &amp;amp;</p>", "a &lt;b> &amp;amp;"),
        (
            "<p># not a heading</p><ul><li>- not nested</li></ul>",
            "\\# not a heading\n\n- \\- not nested",
        ),
        ("<p>1. not a list</p>", "1\\. not a list"),
        (
            "loose <em>text</em><p>then a paragraph</p>tail",
            "loose *text*\n\nthen a paragraph\n\ntail",
        ),
    ],
)
def test_markup_subset(page: ModuleType, description: str, expected: str) -> None:
    assert page.notes_markdown(description) == expected


@pytest.mark.parametrize(
    ("assets", "rows"),
    [
        ([], []),
        ([DMG], ["Mac"]),
        ([EXE, "tarot-canvas-1.10.1.tar.gz", DMG], ["Mac", "Windows"]),
    ],
)
def test_a_row_only_for_each_attached_asset_in_template_order(
    page: ModuleType, template: object, about: AboutData, assets: list[str], rows: list[str]
) -> None:
    downloads = page.render_body(template, about, "1.10.1", assets).split("## Get it")[1]
    lines = downloads.splitlines()
    assert [
        line.split(":")[0].removeprefix("- ") for line in lines if line.startswith("- ")
    ] == rows


def test_a_row_links_this_versions_asset(
    page: ModuleType, template: object, about: AboutData
) -> None:
    body = page.render_body(template, about, "1.10.1", [DMG])
    assert (
        f"[{DMG}](https://github.com/arcanaland/tarot-canvas/releases/download/v1.10.1/{DMG})"
        in body
    )


def test_compare_url_is_from_the_next_older_release(
    page: ModuleType, template: object, about: AboutData
) -> None:
    newest, older = about.releases[0], about.releases[1]
    body = page.render_body(template, about, newest.version, [])
    assert (
        f"Changes: https://github.com/arcanaland/tarot-canvas/compare/"
        f"v{older.version}...v{newest.version}"
    ) in body


def test_the_oldest_release_has_no_compare_url(
    page: ModuleType, template: object, about: AboutData
) -> None:
    body = page.render_body(template, about, about.releases[-1].version, [])
    assert body.rstrip().endswith("Changes:")


def test_a_missing_version_raises(page: ModuleType, template: object, about: AboutData) -> None:
    with pytest.raises(page.ReleasePageError, match=r"no <release> for 0\.0\.1"):
        page.render_body(template, about, "0.0.1", [])


@pytest.mark.parametrize("description", ["", "<p>  </p><ul></ul>"])
def test_an_empty_description_raises(page: ModuleType, template: object, description: str) -> None:
    about = _about(Release("2.0.0", "2027-01-01", description=description))
    with pytest.raises(page.ReleasePageError, match="2.0.0"):
        page.render_body(template, about, "2.0.0", [])


def test_title(page: ModuleType) -> None:
    assert page.render_title("1.10.1") == "Tarot Canvas 1.10.1"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, "string body"),
        ({"body": "$notes", "extra": 1}, "string body"),
        ({"body": "$notez"}, r"unknown \$notez"),
        ({"body": "costs $"}, "lone"),
        ({"body": "", "download": {}}, "array"),
        ({"body": "", "download": [{"asset": "a"}]}, "download 1"),
        ({"body": "", "download": [{"asset": "a", "row": "$nme"}]}, r"unknown \$nme"),
    ],
)
def test_a_bad_template_raises(page: ModuleType, data: object, message: str) -> None:
    with pytest.raises(page.ReleasePageError, match=message):
        page.parse_template(data)


def test_the_shipped_template_renders(page: ModuleType, about: AboutData) -> None:
    template = page.load_template(page.TEMPLATE)
    assert page.render_body(template, about, about.releases[0].version, [DMG])


def test_main_exits_1_on_an_error(page: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    assert page.main(["0.0.1"]) == 1
    assert "no <release> for 0.0.1" in capsys.readouterr().err


def test_main_reads_bad_xml_as_an_error(page: ModuleType, tmp_path: Path) -> None:
    appdata = tmp_path / "bad.xml"
    appdata.write_text("<component>", encoding="utf-8")
    assert page.main(["1.0.0", "--appdata", str(appdata)]) == 1
