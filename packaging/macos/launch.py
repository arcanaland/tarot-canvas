"""The bundle's entry point."""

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

    print(f"imported {len(names)} modules on {app.platformName()}")  # noqa: T201
    return 0


if __name__ == "__main__":
    if "--import-check" in sys.argv[1:]:
        sys.exit(import_check())

    from tarot_canvas.main import main

    sys.exit(main())
