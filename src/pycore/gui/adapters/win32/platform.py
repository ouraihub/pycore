"""Load optional GUI dependencies only in the supported test environment."""

from __future__ import annotations

import sys

if sys.platform != "win32" or sys.version_info[:2] != (3, 13):
    raise ImportError("pycore.gui requires Windows and CPython 3.13")

try:
    import pywintypes
    import win32api
    import win32con
    import win32gui
    import win32process
    from PIL import ImageGrab
except ImportError as exc:
    raise ImportError("Install pycore[gui] to use Windows GUI automation") from exc

__all__ = ["ImageGrab", "pywintypes", "win32api", "win32con", "win32gui", "win32process"]
