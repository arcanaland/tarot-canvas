#!/usr/bin/env python3
"""Render a GitHub release from the appdata"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from string import Template

from tarot_canvas.ui.metainfo import AboutData, Release, parse_metainfo

ROOT = Path(__file__).resolve().parent.parent
APPDATA = ROOT / "tarot_canvas" / "resources" / "land.arcana.TarotCanvas.appdata.xml"
TEMPLATE = ROOT / "packaging" / "release-page.toml"

REPO_URL = "https://github.com/arcanaland/tarot-canvas"
TITLE = "Tarot Canvas {version}"

BODY_FIELDS = frozenset({"notes", "downloads", "compare_url"})
ROW_FIELDS = frozenset({"name", "url"})

# Characters markdown would read as syntax anywhere in a line
INLINE_SYNTAX = re.compile(r"([\\`*_\[\]~])")

# A line starting with one of these would become a heading, quote or list
BLOCK_START = re.compile(r"^(#|>|[-+](?=\s))")
ORDERED_START = re.compile(r"^(\d+)([.)])(?=\s)")
ENTITY = re.compile(r"&(?=#?\w+;)")
WHITESPACE = re.compile(r"\s+")
BLANK_RUNS = re.compile(r"\n{3,}")


class ReleasePageError(Exception):
    pass


@dataclass(frozen=True)
class DownloadRow:
    asset: str
    row: Template


@dataclass(frozen=True)
class PageTemplate:
    body: Template
    downloads: tuple[DownloadRow, ...]


def _template(text: str, fields: frozenset[str], where: str) -> Template:
    template = Template(text)
    if not template.is_valid():
        raise ReleasePageError(f"{where}: a lone $ (write $$ for a dollar sign)")
    if unknown := set(template.get_identifiers()) - fields:
        raise ReleasePageError(
            f"{where}: unknown ${', $'.join(sorted(unknown))}; "
            f"known are ${', $'.join(sorted(fields))}"
        )
    return template


def _download_row(data: object, index: int) -> DownloadRow:
    match data:
        case {"asset": str(asset), "row": str(row), **rest} if not rest:
            return DownloadRow(asset, _template(row, ROW_FIELDS, f"download {index}"))
        case _:
            raise ReleasePageError(f"download {index}: needs exactly a string asset and row")


def parse_template(data: object) -> PageTemplate:
    match data:
        case {"body": str(body), **rest} if set(rest) <= {"download"}:
            match rest.get("download", []):
                case list(rows):
                    downloads = tuple(_download_row(row, i) for i, row in enumerate(rows, 1))
                case _:
                    raise ReleasePageError("download must be an array of tables")
            return PageTemplate(_template(body, BODY_FIELDS, "body"), downloads)
        case _:
            raise ReleasePageError("the template needs a string body and only [[download]]")


def load_template(path: Path) -> PageTemplate:
    try:
        return parse_template(tomllib.loads(path.read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as exc:
        raise ReleasePageError(f"{path}: {exc}") from exc


def _escape(text: str) -> str:
    text = INLINE_SYNTAX.sub(r"\\\1", text)
    return ENTITY.sub("&amp;", text).replace("<", "&lt;")


def _escape_block_start(block: str) -> str:
    block = BLOCK_START.sub(r"\\\1", block, count=1)
    return ORDERED_START.sub(r"\1\\\2", block, count=1)


def _collapse(text: str) -> str:
    return WHITESPACE.sub(" ", text)


def _code(element: ET.Element) -> str:
    text = _collapse("".join(element.itertext())).strip()
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}" if text else ""


def _inline_children(element: ET.Element) -> str:
    parts = [_escape(element.text or "")]
    for child in element:
        parts.append(_inline_element(child))
        parts.append(_escape(child.tail or ""))
    return _collapse("".join(parts))


def _inline_element(element: ET.Element) -> str:
    match element.tag:
        case "code":
            return _code(element)
        case "em":
            inner = _inline_children(element)
            if not inner.strip():
                return inner
            # *x* only renders with no space inside its delimiters
            lead = " " if inner[0].isspace() else ""
            trail = " " if inner[-1].isspace() else ""
            return f"{lead}*{inner.strip()}*{trail}"
        case _:
            return _inline_children(element)


def _block(element: ET.Element) -> str:
    return _escape_block_start(_inline_children(element).strip())


def _list(element: ET.Element) -> str:
    marker = "1." if element.tag == "ol" else "-"
    items = (_block(item) for item in element)
    return "\n".join(f"{marker} {item}" for item in items if item)


def notes_markdown(description: str) -> str:
    """Markdown for a Release.description, which metainfo has cut down to ALLOWED_MARKUP"""
    root = ET.fromstring(f"<description>{description}</description>")
    blocks: list[str] = []
    # Text and inline markup outside any <p> still reads as a paragraph
    loose = ET.Element("p")
    loose.text = root.text

    def flush() -> None:
        nonlocal loose
        if block := _block(loose):
            blocks.append(block)
        loose = ET.Element("p")

    for child in root:
        match child.tag:
            case "p" | "ul" | "ol":
                flush()
                blocks.append(_block(child) if child.tag == "p" else _list(child))
                loose.text = child.tail
            case _:
                loose.append(child)
    flush()
    return "\n\n".join(block for block in blocks if block)


def find_release(about: AboutData, version: str) -> tuple[Release, Release | None]:
    """The release for version, and the next older one if there is one"""
    for index, release in enumerate(about.releases):
        if release.version == version:
            if not release.description:
                raise ReleasePageError(f"the <release> for {version} has no description")
            older = about.releases[index + 1] if index + 1 < len(about.releases) else None
            return release, older
    raise ReleasePageError(f"the appdata has no <release> for {version}")


def tag_name(version: str) -> str:
    return f"v{version}"


def asset_url(version: str, name: str) -> str:
    # Per version
    return f"{REPO_URL}/releases/download/{tag_name(version)}/{name}"


def compare_url(older: Release | None, release: Release) -> str:
    if older is None:
        return ""
    return f"{REPO_URL}/compare/{tag_name(older.version)}...{tag_name(release.version)}"


def render_title(version: str) -> str:
    return TITLE.format(version=version)


def render_body(
    template: PageTemplate, about: AboutData, version: str, assets: Iterable[str]
) -> str:
    """The page for version, with a download row for each attached asset the template knows"""
    release, older = find_release(about, version)
    notes = notes_markdown(release.description)
    if not notes:
        raise ReleasePageError(f"the <release> for {version} has an empty description")

    attached = set(assets)
    downloads = "\n".join(
        download.row.substitute(name=download.asset, url=asset_url(version, download.asset))
        for download in template.downloads
        if download.asset in attached
    )
    body = template.body.substitute(
        notes=notes, downloads=downloads, compare_url=compare_url(older, release)
    )
    return BLANK_RUNS.sub("\n\n", body).strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", metavar="VERSION")
    parser.add_argument("--title", action="store_true", help="print title only")
    parser.add_argument(
        "--asset",
        action="append",
        default=[],
        metavar="NAME",
        help="an attached asset's file name",
    )
    parser.add_argument(
        "--every-download",
        action="store_true",
        help="render as if every download the template lists were attached",
    )
    parser.add_argument("--appdata", type=Path, default=APPDATA)
    parser.add_argument("--template", type=Path, default=TEMPLATE)
    args = parser.parse_args(argv)

    if args.title:
        print(render_title(args.version))
        return 0

    try:
        about = parse_metainfo(args.appdata.read_text(encoding="utf-8"))
        template = load_template(args.template)
        assets = [d.asset for d in template.downloads] if args.every_download else args.asset
        print(render_body(template, about, args.version, assets), end="")
    except (OSError, ET.ParseError, ReleasePageError) as exc:
        print(f"release_page: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
