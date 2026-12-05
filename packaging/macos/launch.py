"""The bundle's entry point.

Not tarot_canvas/main.py itself: run as a script it would be imported twice, once as
__main__ and once as tarot_canvas.main.

--import-check imports every tarot_canvas module and starts a QApplication, then exits.
It is what `just mac check` runs, so a module or Qt plugin the bundle left out fails
the build rather than a user's first launch.
"""

import sys


def import_check() -> int:
    import importlib
    import pkgutil

    from PyQt6.QtWidgets import QApplication

    import tarot_canvas

    names = [m.name for m in pkgutil.walk_packages(tarot_canvas.__path__, "tarot_canvas.")]
    for name in names:
        importlib.import_module(name)
    app = QApplication(sys.argv[:1])
    print(f"imported {len(names)} tarot_canvas modules on {app.platformName()}")  # noqa: T201
    return 0


if __name__ == "__main__":
    if "--import-check" in sys.argv[1:]:
        sys.exit(import_check())

    from tarot_canvas.main import main

    sys.exit(main())
