# -*- mode: python -*-
# PyInstaller spec for the macOS app. On Linux it builds the same one-folder app
# without the .app wrapper, which is how the recipe is tried off a Mac.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

from tarot_canvas._version import __version__
from tarot_canvas.ui.metainfo import APP_ID
from tarot_canvas.ui.strings import MAIN_WINDOW

here = Path(SPECPATH)  # noqa: F821 (PyInstaller defines it)
name = MAIN_WINDOW["app_name"]
mac = sys.platform == "darwin"

a = Analysis(  # noqa: F821
    [str(here / "launch.py")],
    # Some modules are imported lazily, inside functions, so the import graph misses them
    hiddenimports=collect_submodules("tarot_canvas"),
    # Everything under resources/ is reached through importlib.resources
    datas=collect_data_files("tarot_canvas"),
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    exclude_binaries=True,
    name=name if mac else "tarot-canvas",
    console=False,
    argv_emulation=False,
    # Ad hoc signing: the bundle is signed as a whole by the recipe afterwards
    codesign_identity=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="tarot-canvas")  # noqa: F821

if mac:
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{name}.app",
        icon=str(here / "build" / "TarotCanvas.icns"),
        # The data and settings folders are keyed by this; changing it orphans a library
        bundle_identifier=APP_ID,
        version=__version__,
        info_plist={
            "CFBundleName": name,
            "CFBundleDisplayName": name,
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            # The oldest macOS arcana-tarot publishes a wheel for
            "LSMinimumSystemVersion": "14.0",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
        },
    )
