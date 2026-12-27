"""Load optional GUI dependencies only in the supported test environment."""

from __future__ import annotations

import sys

if sys.platform != "win32" or not (3, 13) <= sys.version_info[:2] < (3, 16):
    raise ImportError("pycore.gui requires Windows and CPython 3.13 through 3.15")

try:
    import pywintypes
    import win32api
    import win32con
    import win32gui
    import win32process
    from PIL import ImageGrab
except ImportError as exc:
    raise ImportError("Install pycore[gui] to use Windows GUI automation") from exc


def uia_filename_edit(dialog_hwnd: int) -> int | None:
    """Return the unique visible filename Edit HWND exposed by UI Automation."""
    from pywinauto import Desktop

    dialog = Desktop(backend="uia").window(handle=dialog_hwnd)
    candidates = []
    combo = dialog.child_window(auto_id="FileNameControlHost", control_type="ComboBox")
    try:
        exists = combo.exists(timeout=0.2)
    except Exception:
        return None
    if exists:
        candidates.extend(
            edit.handle
            for edit in combo.wrapper_object().descendants(control_type="Edit")
            if edit.is_visible() and edit.is_enabled() and edit.handle
        )
    if not candidates:
        return None
    if len(set(candidates)) != 1:
        raise RuntimeError("Ambiguous UI Automation filename controls")
    return candidates[0]


__all__ = [
    "ImageGrab",
    "pywintypes",
    "uia_filename_edit",
    "win32api",
    "win32con",
    "win32gui",
    "win32process",
]
