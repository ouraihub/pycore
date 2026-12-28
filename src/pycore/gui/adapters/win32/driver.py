"""Concrete PID-checked Win32 implementation of the public window protocol."""

from __future__ import annotations

import ctypes
import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from math import ceil
from pathlib import Path

from ...core.contracts import DialogControl, UIAControl, UIASelector, WindowSnapshot, WindowSpec
from ...core.errors import (
    ControlNotFoundError,
    FocusError,
    InteractionError,
    InteractionTimeoutError,
    WindowOwnershipError,
)
from ...core.geometry import ClientGeometry
from .platform import (
    ImageGrab,
    pywintypes,
    uia_filename_edit,
    win32api,
    win32con,
    win32gui,
    win32process,
)

_INTERACTION_TIMEOUT = 8.0
_ERROR_TIMEOUT = 1460  # WinError.h: ERROR_TIMEOUT
_FILENAME_CONTROL_IDS = (0x047C, 0x0480)  # Explorer cmb13 and legacy edt1.


def _filename_control(controls: list[DialogControl]) -> DialogControl:
    standard = [item for item in controls if item.control_id in _FILENAME_CONTROL_IDS]
    candidates = standard or [
        item for item in controls
        if item.class_name in ("Edit", "ComboBox") and item.visible and item.enabled
    ]
    if len(candidates) != 1:
        visible = [(item.class_name, item.control_id) for item in controls if item.visible]
        ids = [item.control_id for item in candidates]
        raise ControlNotFoundError(
            f"Unique filename edit control not found; candidate IDs={ids}; "
            f"visible controls={visible}"
        )
    return candidates[0]


@contextmanager
def _physical_pixels() -> Iterator[None]:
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


class Win32WindowDriver:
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

    @_physical_pixels()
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

    @_physical_pixels()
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

    def type_ascii(self, text: str) -> None:
        """Inject printable ASCII as WM_CHAR, bypassing the active IME."""
        if any(ord(char) > 0x7F or ord(char) < 0x20 for char in text):
            raise ValueError("type_ascii accepts printable ASCII only")
        self._verify_owner()
        self.focus()
        for char in text:
            win32gui.PostMessage(self.hwnd, win32con.WM_CHAR, ord(char), 0)
        time.sleep(0.15)
        self._step("type_ascii", characters=len(text))

    def type_text(self, text: str, *, replace: bool = False) -> None:
        self.focus()

        import win32clipboard

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
        if replace:
            self.send_key(ord("A"), ctrl=True)
        self.send_key(ord("V"), ctrl=True)
        self._step("type_text", characters=len(text), replace=replace)

    def find_control_by_id(self, control_id: int) -> DialogControl:
        candidates = [item for item in self.controls() if item.control_id == control_id]
        if not candidates:
            raise ControlNotFoundError(f"Control not found id={control_id}")
        return candidates[0]

    def uia_controls(self, *, max_depth: int = 8, max_nodes: int = 4096) -> list[UIAControl]:
        self._verify_owner()
        if max_depth < 0 or max_nodes < 1:
            raise ValueError("UIA limits must be non-negative depth and positive node count")
        from pywinauto import Desktop

        root = Desktop(backend="uia").window(handle=self.hwnd)
        found: list[UIAControl] = []
        stack: list[tuple[object, int | None, int]] = [(root, None, 0)]
        while stack and len(found) < max_nodes:
            parent, parent_index, depth = stack.pop()
            for child in reversed(parent.children()):
                if len(found) >= max_nodes:
                    break
                info = child.element_info
                if info.process_id != self.pid:
                    continue
                index = len(found)
                rect = info.rectangle
                found.append(UIAControl(
                    index=index,
                    parent_index=parent_index,
                    automation_id=info.automation_id or "",
                    control_type=info.control_type or "",
                    name=info.name or "",
                    visible=bool(info.visible),
                    enabled=bool(info.enabled),
                    rectangle=(rect.left, rect.top, rect.right, rect.bottom),
                ))
                if depth < max_depth:
                    stack.append((child, index, depth + 1))
        return found

    def find_uia_control(self, selector: UIASelector) -> UIAControl:
        if (
            selector.automation_id is None
            and selector.control_type is None
            and selector.name is None
        ):
            raise ValueError("A UIA selector must specify at least one property")
        candidates = [
            item for item in self.uia_controls()
            if (selector.automation_id is None or item.automation_id == selector.automation_id)
            and (selector.control_type is None or item.control_type == selector.control_type)
            and (selector.name is None or item.name == selector.name)
            and item.visible and item.enabled
        ]
        if not candidates:
            raise ControlNotFoundError("UI Automation control not found")
        if len(candidates) != 1:
            raise ControlNotFoundError(
                f"Ambiguous UI Automation control: {len(candidates)} matches"
            )
        return candidates[0]

    @_physical_pixels()
    def click_uia(self, selector: UIASelector) -> None:
        self._verify_owner()
        control = self.find_uia_control(selector)
        left, top, right, bottom = control.rectangle
        _, _, width, height = win32gui.GetClientRect(self.hwnd)
        origin_x, origin_y = win32gui.ClientToScreen(self.hwnd, (0, 0))
        x = round((left + right) / 2 - origin_x)
        y = round((top + bottom) / 2 - origin_y)
        if not (0 <= x < width and 0 <= y < height):
            raise InteractionError("UI Automation control is outside the owned window client area")
        self.click_client(x, y)

    def wait_for_uia_control(
        self,
        selector: UIASelector,
        *,
        timeout: float = 3.0,
        poll_interval: float = 0.05,
    ) -> UIAControl:
        self._verify_owner()
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("UIA wait timeout and poll interval must be positive")
        deadline = time.monotonic() + timeout
        last_error: ControlNotFoundError | None = None
        while True:
            try:
                return self.find_uia_control(selector)
            except ControlNotFoundError as exc:
                last_error = exc
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise InteractionTimeoutError(
                    "UI Automation control did not become available",
                    step="wait_for_uia_control",
                ) from last_error
            time.sleep(min(poll_interval, remaining))

    def _find_control(self, text: str, class_name: str | None) -> DialogControl:
        candidates = [
            item for item in self.controls()
            if item.text == text and (
                class_name is None or item.class_name == class_name
            )
        ]
        if not candidates:
            raise ControlNotFoundError(
                f"Control not found text={text!r} class={class_name!r}"
            )
        return candidates[0]

    def _send_control_message(
        self, hwnd: int, message: int, value: int | str, deadline: float, *, step: str
    ) -> int:
        self._verify_owner()
        thread, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid != self.pid or not win32gui.IsChild(self.hwnd, hwnd):
            raise WindowOwnershipError("Control no longer belongs to the owned window")
        if thread == win32api.GetCurrentThreadId():
            raise InteractionError("Cannot send a bounded message to the calling thread")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise InteractionTimeoutError("Native control interaction timed out", step=step)
        win32api.SetLastError(0)
        try:
            _, result = win32gui.SendMessageTimeout(
                hwnd, message, 0, value, win32con.SMTO_BLOCK, ceil(remaining * 1000)
            )
        except pywintypes.error as exc:
            if exc.winerror == _ERROR_TIMEOUT or (
                exc.winerror == 0 and time.monotonic() >= deadline
            ):
                raise InteractionTimeoutError(
                    "Native control interaction timed out", step=step
                ) from exc
            raise InteractionError("Native control message failed", step=step) from exc
        return result

    def scroll_into_view(self, selector: UIASelector) -> None:
        self._verify_owner()
        from pywinauto import Desktop
        root = Desktop(backend="uia").window(handle=self.hwnd)
        matches = [
            item for item in root.descendants()
            if (
                selector.automation_id is None
                or item.element_info.automation_id == selector.automation_id
            )
            and (
                selector.control_type is None
                or item.element_info.control_type == selector.control_type
            )
            and (selector.name is None or item.element_info.name == selector.name)
        ]
        if len(matches) != 1:
            raise ControlNotFoundError(f"Expected one UI Automation control for {selector!r}")
        matches[0].iface_scroll_item.ScrollIntoView()
    def click_control(self, text: str, *, class_name: str | None = None) -> None:
        control = self._find_control(text, class_name)
        self.focus()
        self._send_control_message(
            control.hwnd, win32con.BM_CLICK, 0,
            time.monotonic() + _INTERACTION_TIMEOUT, step="click_control",
        )
        time.sleep(0.15)
        self._step("click_control", class_name=control.class_name)

    def focus_control(self, text: str, *, class_name: str | None = None) -> None:
        control = self._find_control(text, class_name)
        self._verify_owner()
        self.focus()
        win32gui.SetFocus(control.hwnd)
        time.sleep(0.05)
        self._step("focus_control", class_name=control.class_name)

    def screenshot(self, path: Path) -> WindowSnapshot:
        return self._screenshot(path, client=False)

    def screenshot_client(self, path: Path) -> WindowSnapshot:
        """Capture pixels in the same client coordinates as click_client."""
        return self._screenshot(path, client=True)

    @_physical_pixels()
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

    def _pointer(self, x: int, y: int) -> tuple[int, int]:
        self.focus()
        left, top, right, bottom = win32gui.GetClientRect(self.hwnd)
        if not (left <= x < right and top <= y < bottom):
            self._step("pointer_rejected", x=x, y=y, reason="outside_client")
            raise InteractionError(f"Point {(x, y)} is outside the client area")
        point = win32gui.ClientToScreen(self.hwnd, (x, y))
        hit = win32gui.WindowFromPoint(point)
        if win32gui.GetAncestor(hit, win32con.GA_ROOT) != self.hwnd:
            self._step("pointer_rejected", x=x, y=y, reason="outside_owned_window")
            raise InteractionError(f"Client point {(x, y)} is outside owned window")
        return point

    @_physical_pixels()
    def click_client(self, x: int, y: int) -> None:
        point = self._pointer(x, y)
        win32api.SetCursorPos(point)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.2)
        self._step(
            "click_client", x=x, y=y, screen_x=point[0], screen_y=point[1]
        )

    @_physical_pixels()
    def hover_client(self, x: int, y: int) -> None:
        point = self._pointer(x, y)
        win32api.SetCursorPos(point)
        time.sleep(0.3)
        self._step(
            "hover_client", x=x, y=y, screen_x=point[0], screen_y=point[1]
        )

    def send_key(
        self, virtual_key: int, *, ctrl: bool = False,
        shift: bool = False, alt: bool = False
    ) -> None:
        self.focus()
        modifiers = ([win32con.VK_CONTROL] if ctrl else []) + (
            [win32con.VK_SHIFT] if shift else []
        ) + ([win32con.VK_MENU] if alt else [])
        for key in modifiers:
            win32api.keybd_event(key, 0, 0, 0)
        win32api.keybd_event(virtual_key, 0, 0, 0)
        win32api.keybd_event(virtual_key, 0, win32con.KEYEVENTF_KEYUP, 0)
        for key in reversed(modifiers):
            win32api.keybd_event(key, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.15)
        self._step(
            "send_key", virtual_key=virtual_key, ctrl=ctrl,
            shift=shift, alt=alt,
        )

    def controls(self) -> list[DialogControl]:
        self._verify_owner()
        controls: list[DialogControl] = []

        def visit(hwnd: int, _: int) -> bool:
            if win32gui.IsWindow(hwnd):
                controls.append(
                    DialogControl(
                        hwnd,
                        win32gui.GetClassName(hwnd),
                        win32gui.GetWindowText(hwnd),
                        win32gui.GetDlgCtrlID(hwnd),
                        bool(win32gui.IsWindowVisible(hwnd)),
                        bool(win32gui.IsWindowEnabled(hwnd)),
                    )
                )
            return True

        win32gui.EnumChildWindows(self.hwnd, visit, 0)
        self._step("enumerate_controls", count=len(controls))
        return controls

    def set_filename(self, filename: str, *, cancel: bool = False) -> None:
        deadline = time.monotonic() + _INTERACTION_TIMEOUT
        controls = self.controls()
        usable = {
            win32gui.GetDlgCtrlID(item.hwnd): item
            for item in controls
            if win32gui.IsWindowVisible(item.hwnd)
            and win32gui.IsWindowEnabled(item.hwnd)
        }
        button_id = win32con.IDCANCEL if cancel else win32con.IDOK
        button = usable.get(button_id)
        edit = None
        if not cancel:
            hwnd = uia_filename_edit(self.hwnd)
            if hwnd is not None:
                edit = DialogControl(
                    hwnd,
                    win32gui.GetClassName(hwnd),
                    "",
                    win32gui.GetDlgCtrlID(hwnd),
                    bool(win32gui.IsWindowVisible(hwnd)),
                    bool(win32gui.IsWindowEnabled(hwnd)),
                )
                if not edit.visible or not edit.enabled:
                    raise ControlNotFoundError("UI Automation filename edit is unavailable")
            else:
                edit = _filename_control(list(usable.values()))
        if button is None:
            raise ControlNotFoundError(f"Dialog action button not found: {controls!r}")
        if not cancel and not self._send_control_message(
            edit.hwnd, win32con.WM_SETTEXT, filename, deadline, step="set_filename"
        ):
            raise InteractionError("Native dialog rejected the filename")
        self._send_control_message(
            button.hwnd, win32con.BM_CLICK, 0, deadline, step="dialog_button"
        )
        while win32gui.IsWindow(self.hwnd):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise InteractionTimeoutError("Native dialog did not close", step="dialog_close")
            time.sleep(min(0.05, remaining))
        self._step("set_filename", cancel=cancel)
