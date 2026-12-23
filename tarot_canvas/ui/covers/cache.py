"""Scaled, device-pixel-ratio-aware cover pixmaps, cached by request."""

import os
from collections import OrderedDict
from collections.abc import Callable, Hashable

from PyQt6.QtGui import QPixmap

from tarot_canvas.ui.canvas.detail import art_size, fit_device_size, read_art


class CoverCache:
    """Cache of cover pixmaps keyed by (path, mtime, well size, device pixel ratio)."""

    def __init__(self, capacity=256):
        self._capacity = capacity
        self._pixmaps = {}

    def clear(self):
        self._pixmaps.clear()

    def get(self, path, well_size, device_pixel_ratio=1.0):
        modified = modified_ns(path)
        if path and modified is None:
            return None
        key = (path, modified, well_size.width(), well_size.height(), round(device_pixel_ratio, 3))
        if key in self._pixmaps:
            return self._pixmaps[key]

        pixmap = self._decode(path, well_size, device_pixel_ratio)
        if len(self._pixmaps) >= self._capacity:
            self._pixmaps.clear()
        self._pixmaps[key] = pixmap
        return pixmap

    @staticmethod
    def _decode(path, well_size, device_pixel_ratio):
        if not path:
            return None

        source = art_size(path)
        if not source.isValid() or source.isEmpty():
            return None

        size = fit_device_size(source, well_size, device_pixel_ratio)
        if size.isEmpty():
            return None
        image = read_art(str(path), size)
        if image.isNull():
            return None

        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(device_pixel_ratio)
        return pixmap


class PixmapBudget:
    """Drawn pixmaps by key, the least recently used dropped once they pass a byte budget"""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self.used = 0
        self._pixmaps: OrderedDict[Hashable, QPixmap] = OrderedDict()

    def __len__(self) -> int:
        return len(self._pixmaps)

    def get(self, key: Hashable, draw: Callable[[], QPixmap]) -> QPixmap:
        pixmap = self._pixmaps.get(key)
        if pixmap is not None:
            self._pixmaps.move_to_end(key)
            return pixmap
        pixmap = self._pixmaps[key] = draw()
        self.used += _bytes(pixmap)
        while self.used > self.max_bytes:
            _, dropped = self._pixmaps.popitem(last=False)
            self.used -= _bytes(dropped)
        return pixmap


def _bytes(pixmap: QPixmap) -> int:
    return pixmap.width() * pixmap.height() * pixmap.depth() // 8


def modified_ns(path):
    """path's st_mtime_ns, or None when there is no file"""
    try:
        return os.stat(path).st_mtime_ns
    except (OSError, TypeError, ValueError):
        return None
