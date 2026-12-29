"""Ownership, focus and physical geometry of a Windows test window."""

from __future__ import annotations

import ctypes
import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from ...core.contracts import WindowSnapshot, WindowSpec
from ...core.errors import FocusError, InteractionError, WindowOwnershipError
from ...core.geometry import ClientGeometry
from .platform import ImageGrab, pywintypes, win32api, win32con, win32gui, win32process


@contextmanager
def physical_pixels() -> Iterator[None]:
    # Match per-monitor-aware windows and Pillow's physical screen pixels
    # without changing the test runner's process-wide DPI awareness.
    set_context = ctypes.windll.user32.SetThreadDpiAwarenessContext
    set_context.argtypes = [ctypes.c_void_p]
    set_context.restype = ctypes.c_void_p
    previous = set_context(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    if not previous:
        raise InteractionError("Could not enter per-monitor DPI context")
    try:
        yield
    finally:
        set_context(previous)


def owned_windows(pid: int, *, visible_only: bool = True) -> list[int]:
    found: list[int] = []

    def visit(hwnd: int, _: int) -> bool:
        if win32gui.IsWindow(hwnd):
            _, owner = win32process.GetWindowThreadProcessId(hwnd)
            if owner == pid and (not visible_only or win32gui.IsWindowVisible(hwnd)):
                found.append(hwnd)
        return True

    win32gui.EnumWindows(visit, 0)
    return found


def matches_window(hwnd: int, spec: WindowSpec) -> bool:
    if spec.class_name is not None and win32gui.GetClassName(hwnd) != spec.class_name:
        return False
    title = win32gui.GetWindowText(hwnd)
    if spec.title is not None and title != spec.title:
        return False
    return spec.title_contains is None or spec.title_contains in title


class OwnedWindow:
    def __init__(
        self, pid: int, hwnd: int, logger: logging.Logger | None = None,
        spec: WindowSpec | None = None,
    ) -> None:
        self.pid = pid
        self.hwnd = hwnd
        self.logger = logger
        self.spec = spec
        self._verify_owner()

    def _step(self, action: str, **details: object) -> None:
        if self.logger is not None:
            safe_details = {
                key: str(value) if isinstance(value, Path) else value
                for key, value in details.items()
            }
            self.logger.info(
                "interaction",
                extra={"event": "interaction", "pid": self.pid,
                       "hwnd": self.hwnd, "step": action,
                       "details": safe_details},
            )

    def _focus_diagnostic(self) -> str:
        foreground = win32gui.GetForegroundWindow()
        foreground_thread, foreground_pid = (
            win32process.GetWindowThreadProcessId(foreground) if foreground else (0, 0)
        )
        return (
            f"target_hwnd={self.hwnd:#x} "
            f"target_visible={bool(win32gui.IsWindowVisible(self.hwnd))} "
            f"target_iconic={bool(win32gui.IsIconic(self.hwnd))} "
            f"foreground_hwnd={foreground:#x} "
            f"foreground_pid={foreground_pid} "
            f"foreground_thread={foreground_thread} "
            f"target_thread={win32process.GetWindowThreadProcessId(self.hwnd)[0]} "
            f"target_rect={win32gui.GetWindowRect(self.hwnd)}"
        )

    def _rebind(self) -> bool:
        if self.spec is None:
            return False
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            matches = [
                hwnd for hwnd in owned_windows(self.pid)
                if matches_window(hwnd, self.spec)
            ]
            if len(matches) == 1:
                old = self.hwnd
                self.hwnd = matches[0]
                self._step("window_rebound", old_hwnd=old, new_hwnd=self.hwnd)
                return True
            time.sleep(0.05)
        return False

    def _verify_owner(self) -> None:
        if not win32gui.IsWindow(self.hwnd) and not self._rebind():
            raise WindowOwnershipError(f"HWND {self.hwnd:#x} no longer exists")
        _, actual_pid = win32process.GetWindowThreadProcessId(self.hwnd)
        if actual_pid != self.pid:
            raise WindowOwnershipError(
                f"HWND {self.hwnd:#x} belongs to PID {actual_pid}, expected {self.pid}"
            )

    @physical_pixels()
    def snapshot(self) -> WindowSnapshot:
        self._verify_owner()
        return WindowSnapshot(
            pid=self.pid,
            hwnd=self.hwnd,
            title=win32gui.GetWindowText(self.hwnd),
            class_name=win32gui.GetClassName(self.hwnd),
            window_rect=win32gui.GetWindowRect(self.hwnd),
            client_rect=win32gui.GetClientRect(self.hwnd),
            dpi=ctypes.windll.user32.GetDpiForWindow(self.hwnd),
        )

    def geometry(self) -> ClientGeometry:
        """Return current physical client dimensions and monitor DPI."""
        snapshot = self.snapshot()
        _, _, width, height = snapshot.client_rect
        return ClientGeometry(width, height, snapshot.dpi)

    def client_point(self, x: float, y: float) -> tuple[int, int]:
        """Resolve a normalized client point and validate its bounds."""
        geometry = self.geometry()
        return geometry.require_inside(*geometry.from_fraction(x, y))

    def focus(self) -> None:
        self._verify_owner()
        current_thread = win32api.GetCurrentThreadId()
        target_thread, _ = win32process.GetWindowThreadProcessId(self.hwnd)
        foreground = win32gui.GetForegroundWindow()
        foreground_thread = (
            win32process.GetWindowThreadProcessId(foreground)[0]
            if foreground else 0
        )
        user32 = ctypes.windll.user32
        user32.AllowSetForegroundWindow(self.pid)
        for _ in range(3):
            attached: list[int] = []
            try:
                for thread in (target_thread, foreground_thread):
                    if (
                        thread and thread != current_thread and thread not in attached
                        and user32.AttachThreadInput(current_thread, thread, True)
                    ):
                        attached.append(thread)
                if win32gui.IsIconic(self.hwnd):
                    win32gui.ShowWindow(self.hwnd, win32con.SW_RESTORE)
                try:
                    win32gui.SetWindowPos(
                        self.hwnd,
                        win32con.HWND_TOP,
                        0,
                        0,
                        0,
                        0,
                        win32con.SWP_NOMOVE | win32con.SWP_NOSIZE |
                        win32con.SWP_SHOWWINDOW,
                    )
                except pywintypes.error as exc:
                    if exc.winerror != 1400 or not self._rebind():
                        raise
                    target_thread, _ = win32process.GetWindowThreadProcessId(
                        self.hwnd
                    )
                    continue
                win32gui.BringWindowToTop(self.hwnd)
                user32.SetForegroundWindow(self.hwnd)
                user32.SetActiveWindow(self.hwnd)
                user32.SetFocus(self.hwnd)
                time.sleep(0.12)
                if win32gui.GetForegroundWindow() == self.hwnd:
                    self._step("focus", result="passed")
                    return
            finally:
                for thread in reversed(attached):
                    user32.AttachThreadInput(current_thread, thread, False)
            time.sleep(0.08)
        details = self._focus_diagnostic()
        self._step("focus_failed", diagnostic=details)
        raise FocusError(f"Could not focus owned window: {details}")

    def maximize(self) -> None:
        self._verify_owner()
        win32gui.ShowWindow(self.hwnd, win32con.SW_MAXIMIZE)
        self.focus()
        self._step("maximize")

    @physical_pixels()
    def resize_client(self, width: int, height: int) -> WindowSnapshot:
        self._verify_owner()
        if width <= 0 or height <= 0:
            raise ValueError("Client dimensions must be positive")
        for _ in range(3):
            left, top, right, bottom = win32gui.GetWindowRect(self.hwnd)
            _, _, client_width, client_height = win32gui.GetClientRect(self.hwnd)
            delta_width = width - client_width
            delta_height = height - client_height
            win32gui.SetWindowPos(
                self.hwnd,
                None,
                left,
                top,
                right - left + delta_width,
                bottom - top + delta_height,
                win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE,
            )
            self.focus()
            result = self.snapshot()
            actual = result.client_rect[2:]
            if actual == (width, height):
                self._step(
                    "resize_client", width=width, height=height,
                    result="passed",
                )
                return result
        raise InteractionError(
            f"Requested client {width}x{height}, got "
            f"{result.client_rect[2]}x{result.client_rect[3]}"
        )

    def screenshot(self, path: Path) -> WindowSnapshot:
        return self._screenshot(path, client=False)

    def screenshot_client(self, path: Path) -> WindowSnapshot:
        """Capture pixels in the same client coordinates as click_client."""
        return self._screenshot(path, client=True)

    @physical_pixels()
    def _screenshot(self, path: Path, *, client: bool) -> WindowSnapshot:
        self.focus()
        info = self.snapshot()
        bounds = info.window_rect
        if client:
            left, top, right, bottom = info.client_rect
            bounds = (
                *win32gui.ClientToScreen(self.hwnd, (left, top)),
                *win32gui.ClientToScreen(self.hwnd, (right, bottom)),
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab(bounds, all_screens=True).save(path)
        self._step("screenshot", image=path.name, client=client)
        path.with_suffix(path.suffix + ".json").write_text(
            json.dumps(asdict(info), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return info
