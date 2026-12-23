from pathlib import Path

import pytest

from tarot_canvas.utils import path_helper


@pytest.fixture
def flatpak_env(monkeypatch, tmp_path):
    """Simulate a Flatpak sandbox."""

    def _apply(app_id):
        data = tmp_path / ".var" / "app" / app_id / "data"
        monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
        monkeypatch.setattr(path_helper.os.path, "exists", lambda p: p == "/.flatpak-info")
        monkeypatch.setattr(path_helper, "xdg_data_home", lambda: data)
        return data

    return _apply


@pytest.fixture
def mac_env(monkeypatch, tmp_path):
    """Simulate the Mac, as the build whose identifier is given."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(path_helper, "_platform", lambda: "darwin")
    monkeypatch.setattr(path_helper.os.path, "exists", lambda p: False)

    def _apply(app_id):
        monkeypatch.setattr(path_helper, "app_id", lambda: app_id)
        return tmp_path / "Library"

    return _apply


def test_data_directory_follows_the_app_id(flatpak_env):
    prod = flatpak_env("land.arcana.TarotCanvas")
    assert path_helper.get_data_directory() == prod

    devel = flatpak_env("land.arcana.TarotCanvas.Devel")
    assert path_helper.get_data_directory() == devel
    assert devel != prod


def test_devel_and_production_decks_do_not_share_a_write_path(flatpak_env):
    flatpak_env("land.arcana.TarotCanvas")
    prod_primary = path_helper.get_decks_directory()[0]

    flatpak_env("land.arcana.TarotCanvas.Devel")
    devel_primary = path_helper.get_decks_directory()[0]

    assert prod_primary != devel_primary


def test_external_deck_library_stays_shared_under_flatpak(flatpak_env):
    """The read-only escape hatch."""
    flatpak_env("land.arcana.TarotCanvas.Devel")
    assert path_helper.get_decks_directory()[-1] == path_helper.EXTERNAL_DECKS_PATH


def test_app_specific_path_is_appended(flatpak_env):
    data = flatpak_env("land.arcana.TarotCanvas")
    assert path_helper.get_data_directory("tarot-canvas/notes") == data / "tarot-canvas/notes"


def test_outside_flatpak_there_is_no_external_path(monkeypatch, tmp_path):
    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    monkeypatch.setattr(path_helper.os.path, "exists", lambda p: False)
    monkeypatch.setattr(path_helper, "xdg_data_home", lambda: tmp_path)

    assert path_helper.get_data_directory() == tmp_path
    assert path_helper.get_decks_directory() == [tmp_path / "tarot/decks"]


def test_host_default_matches_the_documented_location(monkeypatch):
    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    monkeypatch.setattr(path_helper.os.path, "exists", lambda p: False)
    monkeypatch.setattr(path_helper, "xdg_data_home", lambda: Path.home() / ".local/share")

    assert path_helper.get_decks_directory() == [Path.home() / ".local/share/tarot/decks"]


def test_esoterica_shares_the_shape_of_decks(flatpak_env):
    """The literal `references` segment is gone; the root is `tarot/esoterica`."""
    data = flatpak_env("land.arcana.TarotCanvas")
    assert path_helper.get_esoterica_directories() == [
        data / "tarot/esoterica",
        path_helper.EXTERNAL_ESOTERICA_PATH,
        path_helper.BUNDLED_ESOTERICA_PATH,
    ]


def test_devel_and_production_esoterica_do_not_share_a_write_path(flatpak_env):
    flatpak_env("land.arcana.TarotCanvas")
    prod_primary = path_helper.get_esoterica_directories()[0]

    flatpak_env("land.arcana.TarotCanvas.Devel")
    devel_primary = path_helper.get_esoterica_directories()[0]

    assert prod_primary != devel_primary


def test_outside_flatpak_esoterica_has_no_external_path(monkeypatch, tmp_path):
    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    monkeypatch.setattr(path_helper.os.path, "exists", lambda p: False)
    monkeypatch.setattr(path_helper, "xdg_data_home", lambda: tmp_path)

    assert path_helper.get_esoterica_directories() == [
        tmp_path / "tarot/esoterica",
        path_helper.BUNDLED_ESOTERICA_PATH,
    ]


def test_bundled_esoterica_is_last_under_flatpak(flatpak_env):
    flatpak_env("land.arcana.TarotCanvas")
    roots = path_helper.get_esoterica_directories()

    assert roots[-1] == path_helper.BUNDLED_ESOTERICA_PATH
    assert roots[-2] == path_helper.EXTERNAL_ESOTERICA_PATH
    assert roots[0] != path_helper.BUNDLED_ESOTERICA_PATH
    assert path_helper.BUNDLED_ESOTERICA_PATH.is_dir()


def test_bundled_esoterica_is_last_outside_flatpak(monkeypatch, tmp_path):
    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    monkeypatch.setattr(path_helper.os.path, "exists", lambda p: False)
    monkeypatch.setattr(path_helper, "xdg_data_home", lambda: tmp_path)
    roots = path_helper.get_esoterica_directories()

    assert roots[-1] == path_helper.BUNDLED_ESOTERICA_PATH
    assert roots[-2] == tmp_path / "tarot/esoterica"
    assert roots[0] != path_helper.BUNDLED_ESOTERICA_PATH
    assert path_helper.BUNDLED_ESOTERICA_PATH.is_dir()


def test_cache_directory_honours_xdg_cache_home(monkeypatch, tmp_path):
    monkeypatch.setattr(path_helper, "_platform", lambda: "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    assert path_helper.get_cache_directory() == tmp_path / "cache"
    assert path_helper.get_cache_directory("tarot-canvas/catalog") == (
        tmp_path / "cache" / "tarot-canvas/catalog"
    )


def test_staging_sits_beside_the_first_root_and_is_not_one(flatpak_env):
    flatpak_env("land.arcana.TarotCanvas")
    staging = path_helper.get_staging_directory()
    roots = path_helper.get_decks_directory()

    assert staging.parent == roots[0].parent
    assert staging not in roots


def test_mac_data_and_cache_roots_are_keyed_by_the_identifier(mac_env):
    library = mac_env("land.arcana.TarotCanvas")

    assert path_helper.get_data_directory() == (
        library / "Application Support" / "land.arcana.TarotCanvas"
    )
    assert path_helper.get_cache_directory() == library / "Caches" / "land.arcana.TarotCanvas"
    assert path_helper.get_data_directory("tarot-canvas/notes") == (
        library / "Application Support" / "land.arcana.TarotCanvas" / "tarot-canvas/notes"
    )


def _mac_write_paths() -> list[Path]:
    from tarot_canvas.settings import get_settings

    return [
        path_helper.get_decks_directory()[0],
        path_helper.get_esoterica_directories()[0],
        path_helper.get_staging_directory(),
        Path(get_settings().fileName()),
    ]


def test_mac_builds_do_not_share_a_write_path(mac_env):
    mac_env("land.arcana.TarotCanvas")
    prod = _mac_write_paths()

    mac_env("land.arcana.TarotCanvas.Devel")
    devel = _mac_write_paths()

    for prod_path, devel_path in zip(prod, devel, strict=True):
        assert prod_path != devel_path


def test_mac_decks_read_the_shared_library_second(mac_env):
    library = mac_env("land.arcana.TarotCanvas")

    assert path_helper.get_decks_directory() == [
        library / "Application Support" / "land.arcana.TarotCanvas" / "tarot/decks",
        library / "Application Support" / "tarot" / "decks",
    ]


def test_mac_esoterica_reads_the_shared_library_then_the_bundled(mac_env):
    library = mac_env("land.arcana.TarotCanvas")

    assert path_helper.get_esoterica_directories() == [
        library / "Application Support" / "land.arcana.TarotCanvas" / "tarot/esoterica",
        library / "Application Support" / "tarot" / "esoterica",
        path_helper.BUNDLED_ESOTERICA_PATH,
    ]


def test_mac_paths_stay_out_of_dot_local(mac_env):
    mac_env("land.arcana.TarotCanvas.Devel")
    dot_local = Path.home() / ".local"

    paths = [
        path_helper.get_data_directory(),
        path_helper.get_cache_directory(),
        path_helper.get_staging_directory(),
        *path_helper.get_decks_directory(),
        *path_helper.get_esoterica_directories()[:-1],
    ]
    for path in paths:
        assert not path.is_relative_to(dot_local)


@pytest.fixture
def bundle(monkeypatch):
    """Stand in for the main bundle's identifier."""
    from tarot_canvas.utils import bundle_name

    def _apply(identifier, frozen):
        monkeypatch.setattr(bundle_name, "bundle_identifier", lambda: identifier)
        monkeypatch.setattr(path_helper, "_is_frozen", lambda: frozen)

    return _apply


def test_app_id_outside_a_frozen_bundle_is_devel(bundle):
    bundle("org.python.python", frozen=False)
    assert path_helper.app_id() == "land.arcana.TarotCanvas.Devel"


def test_app_id_of_a_frozen_bundle_is_its_own(bundle):
    bundle("land.arcana.TarotCanvas", frozen=True)
    assert path_helper.app_id() == "land.arcana.TarotCanvas"


def test_app_id_of_a_frozen_bundle_without_one_is_devel(bundle):
    bundle(None, frozen=True)
    assert path_helper.app_id() == "land.arcana.TarotCanvas.Devel"


@pytest.mark.parametrize("frozen", [True, False])
def test_running_from_bundle_is_whether_the_build_is_frozen(
    monkeypatch: pytest.MonkeyPatch, frozen: bool
) -> None:
    monkeypatch.setattr(path_helper, "_is_frozen", lambda: frozen)
    assert path_helper.running_from_bundle() is frozen
