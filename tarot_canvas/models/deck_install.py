"""Install a deck container.

TODO: This will eventually be replaced by libarcana.
"""

import enum
import errno
import logging
import os
import shutil
import tempfile
import tomllib
from pathlib import Path

from tarot_canvas.models.deck_container import (
    DECK_TOML,
    ContainerError,
    Reason,
    unpack_container,
)

log = logging.getLogger(__name__)

PREVIOUS_SUFFIX = ".previous"
PARTIAL_SUFFIX = ".partial"


class InstallReason(enum.Enum):
    DESTINATION_EXISTS = "destination exists"
    FILESYSTEM = "staging and destination are on different filesystems"
    NOT_A_FOLDER = "not a folder"


class InstallError(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(f"{reason.value}: {detail}" if detail else reason.value)
        self.reason = reason
        self.detail = detail


def install_dir_name(identifier, fallback):
    name = identifier.rsplit("/", 1)[-1] if identifier else fallback
    if not name or name in (".", "..") or any(c in name for c in ("/", "\\", "\0", os.sep)):
        raise ValueError(f"not a single path segment: {name!r}")
    return name


def install_container(container_path, dest, staging_root):
    """Unpack the container and rename it to dest."""
    dest = Path(dest)
    if os.path.lexists(dest):
        raise InstallError(InstallReason.DESTINATION_EXISTS, str(dest))
    return _install(container_path, staging_root, dest.name, lambda _staged: dest)


def install_local(container_path, decks_root, staging_root):
    """Unpack a container file into decks_root"""
    decks_root = Path(decks_root)

    def destination(staged):
        with open(staged / DECK_TOML, "rb") as f:
            table = tomllib.load(f).get("deck", {})
        identifier = table.get("identifier") if isinstance(table, dict) else None
        name = install_dir_name(
            identifier if isinstance(identifier, str) else None, Path(container_path).stem
        )
        dest = decks_root / name
        if os.path.lexists(dest):
            raise InstallError(InstallReason.DESTINATION_EXISTS, str(dest))
        return dest

    return _install(container_path, staging_root, Path(container_path).stem, destination)


def open_local(container_path, staging_root):
    """Unpack a container file into a folder of its own under staging_root, and return it"""
    return _unpack(container_path, staging_root, f"{Path(container_path).stem}.open")


def _unpack(container_path, staging_root, prefix):
    """Unpack into a new folder under staging and check its deck.toml"""
    staging_root = Path(staging_root)
    staging_root.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=f"{prefix}.", dir=staging_root))
    try:
        unpack_container(container_path, staged)
        _check_deck_toml(staged / DECK_TOML)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    return staged


def _install(container_path, staging_root, prefix, destination):
    """Unpack into staging, check deck.toml, then rename to destination(staged)"""
    staged = _unpack(container_path, staging_root, prefix)
    try:
        dest = destination(staged)
        dest.parent.mkdir(parents=True, exist_ok=True)
        _rename(staged, dest)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    return dest


def _check_deck_toml(path):
    try:
        with open(path, "rb") as f:
            tomllib.load(f)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ContainerError(Reason.INVALID_DECK_TOML, str(e)) from e


def _rename(staged, dest):
    try:
        os.rename(staged, dest)
    except OSError as e:
        if e.errno == errno.EXDEV:
            _copy_across(staged, dest)
            return
        if e.errno in (errno.EEXIST, errno.ENOTEMPTY, errno.ENOTDIR):
            raise InstallError(InstallReason.DESTINATION_EXISTS, str(dest)) from e
        raise


def replace_deck(staged: Path, dest: Path) -> None:
    """Swap the deck at dest for the one at staged; on failure both stay where they were"""
    if dest.is_symlink() or not dest.is_dir():
        raise InstallError(InstallReason.NOT_A_FOLDER, str(dest))

    previous = dest.with_name(f".{dest.name}{PREVIOUS_SUFFIX}")
    aside = _partial_beside(dest)
    fresh = aside / "new"
    try:
        _bring(staged, fresh)
        os.rename(dest, previous)
        try:
            os.rename(fresh, dest)
        except BaseException:
            os.rename(previous, dest)
            raise
    except BaseException:
        if not staged.exists():
            os.rename(fresh, staged)
        shutil.rmtree(aside, ignore_errors=True)
        raise

    shutil.rmtree(staged, ignore_errors=True)
    try:
        # Renamed first, so a half-deleted copy is never taken for one to restore
        os.rename(previous, aside / "old")
        shutil.rmtree(aside)
    except OSError as e:
        log.warning("Could not delete the replaced copy of %s: %s", dest, e)


def _bring(staged: Path, fresh: Path) -> None:
    """Move staged to fresh, or copy it when they're on different filesystems"""
    try:
        os.rename(staged, fresh)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        shutil.copytree(staged, fresh)


def _partial_beside(dest: Path) -> Path:
    """A new folder beside dest under a hidden name the library skips"""
    return Path(tempfile.mkdtemp(prefix=f".{dest.name}.", suffix=PARTIAL_SUFFIX, dir=dest.parent))


def _copy_across(staged: Path, dest: Path) -> None:
    """Copy staged beside dest, then rename it into place"""
    partial = _partial_beside(dest)
    try:
        shutil.copytree(staged, partial, dirs_exist_ok=True)
        try:
            os.rename(partial, dest)
        except OSError as e:
            if e.errno in (errno.EEXIST, errno.ENOTEMPTY, errno.ENOTDIR):
                raise InstallError(InstallReason.DESTINATION_EXISTS, str(dest)) from e
            raise
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    shutil.rmtree(staged, ignore_errors=True)
