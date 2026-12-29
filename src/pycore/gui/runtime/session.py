"""Lifecycle owner for one test-spawned desktop process."""

from __future__ import annotations

import json
import logging
import subprocess
import time
from pathlib import Path
from types import TracebackType

from pycore.foundation.process import ProcessLauncher, SpawnedProcess, SubprocessLauncher

from ..adapters.win32.driver import Win32WindowDriver
from ..adapters.win32.platform import pywintypes, win32con, win32gui, win32process
from ..adapters.win32.window import matches_window, owned_windows
from ..core.contracts import (
    FrontendAdapter,
    WindowDriver,
    WindowSpec,
)
from ..core.errors import (
    AmbiguousWindowError,
    CleanupError,
    ProcessExitedError,
    ProcessStartError,
    WindowNotFoundError,
)


def unique_window(matches: list[int], spec: WindowSpec, pid: int) -> int | None:
    if len(matches) > 1:
        handles = [f"{hwnd:#x}" for hwnd in matches]
        raise AmbiguousWindowError(
            f"Multiple windows match {spec!r} for PID {pid}: {handles}"
        )
    return matches[0] if matches else None


class GuiSession:
    def __init__(
        self,
        executable: Path,
        adapter: FrontendAdapter,
        evidence_dir: Path,
        logger: logging.Logger,
        *,
        args: tuple[str, ...] = (),
        cwd: Path | None = None,
        window_timeout: float = 12.0,
        process_launcher: ProcessLauncher | None = None,
    ) -> None:
        self.executable = executable.resolve()
        self.adapter = adapter
        self.evidence_dir = evidence_dir
        self.logger = logger
        self.args = args
        self.cwd = (cwd or self.executable.parent).resolve()
        self.window_timeout = window_timeout
        self.process_launcher = (
            SubprocessLauncher() if process_launcher is None else process_launcher
        )
        self.process: SpawnedProcess | None = None
        self.window: WindowDriver | None = None

    def __enter__(self) -> GuiSession:
        if not self.executable.is_file():
            raise ProcessStartError(f"Executable not found: {self.executable}")
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.process = self.process_launcher.start(
                [str(self.executable), *self.adapter.launch_args, *self.args],
                self.cwd,
            )
        except OSError as exc:
            raise ProcessStartError(str(exc)) from exc
        try:
            self.logger.info(
                "process_started",
                extra={"event": "process_started", "pid": self.pid,
                       "exe": self.executable.name},
            )
            self.window = self._wait_for_main_window()
        except BaseException as failure:
            self._cleanup(failure)
            raise
        return self

    @property
    def pid(self) -> int:
        if self.process is None:
            raise RuntimeError("GUI session has not started")
        return self.process.pid

    def _wait_for_main_window(self) -> WindowDriver:
        assert self.process is not None
        deadline = time.monotonic() + self.window_timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise ProcessExitedError(
                    f"PID {self.pid} exited before main window: {self.process.poll()}"
                )
            matches = [
                hwnd for hwnd in owned_windows(self.pid)
                if matches_window(hwnd, self.adapter.main_window)
            ]
            hwnd = unique_window(matches, self.adapter.main_window, self.pid)
            if hwnd is not None:
                self.logger.info(
                    "window_matched",
                    extra={"event": "window_matched", "pid": self.pid,
                           "hwnd": hwnd, "step": "main_window"},
                )
                return Win32WindowDriver(self.pid, hwnd, self.logger,
                                         self.adapter.main_window)
            time.sleep(0.05)
        raise WindowNotFoundError(
            f"No window matching {self.adapter.main_window!r} for PID {self.pid}"
        )

    def refresh_main_window(self) -> WindowDriver:
        """Re-resolve a stable main window after a modal transition."""
        assert self.process is not None
        deadline = time.monotonic() + self.window_timeout
        candidate = None
        stable_since = 0.0
        while time.monotonic() < deadline:
            matches = [
                hwnd for hwnd in owned_windows(self.pid)
                if matches_window(hwnd, self.adapter.main_window)
            ]
            hwnd = unique_window(matches, self.adapter.main_window, self.pid)
            now = time.monotonic()
            if hwnd is None:
                candidate = None
                stable_since = 0.0
            elif hwnd != candidate:
                candidate = hwnd
                stable_since = now
            elif now - stable_since >= 0.25:
                self.window = Win32WindowDriver(
                    self.pid, hwnd, self.logger, self.adapter.main_window
                )
                self.logger.info(
                    "window_refreshed",
                    extra={"event": "window_refreshed", "pid": self.pid,
                           "hwnd": hwnd, "step": "main_window"},
                )
                return self.window
            time.sleep(0.05)
        raise WindowNotFoundError(
            f"No stable window matching {self.adapter.main_window!r} for PID {self.pid}"
        )

    def wait_window(
        self, spec: WindowSpec, *, timeout: float | None = None
    ) -> WindowDriver:
        wait_time = self.window_timeout if timeout is None else timeout
        deadline = time.monotonic() + wait_time
        while time.monotonic() < deadline:
            if self.process is None:
                raise ProcessExitedError("GUI session has not started")
            if self.process.poll() is not None:
                raise ProcessExitedError(
                    f"PID {self.pid} exited while waiting for {spec!r}: "
                    f"{self.process.poll()}"
                )
            matches = [
                hwnd for hwnd in owned_windows(self.pid)
                if matches_window(hwnd, spec)
            ]
            hwnd = unique_window(matches, spec, self.pid)
            if hwnd is not None:
                self.logger.info(
                    "window_matched",
                    extra={"event": "window_matched", "pid": self.pid,
                           "hwnd": hwnd, "step": "wait_window"},
                )
                return Win32WindowDriver(self.pid, hwnd, self.logger, spec)
            time.sleep(0.05)
        raise WindowNotFoundError(
            f"No window matching {spec!r} for PID {self.pid}"
        )

    def wait_dialog(self, title: str, *, timeout: float | None = None) -> WindowDriver:
        return self.wait_window(
            WindowSpec(class_name="#32770", title=title), timeout=timeout
        )

    def capture(self, name: str) -> None:
        if isinstance(self.window, Win32WindowDriver) and not win32gui.IsWindow(
            self.window.hwnd
        ):
            self.refresh_main_window()
        assert self.window is not None
        snapshot = self.window.screenshot(self.evidence_dir / f"{name}.png")
        self.logger.info(
            "screenshot_captured",
            extra={"event": "screenshot_captured", "pid": self.pid,
                   "hwnd": snapshot.hwnd, "step": name},
        )

    def _request_close(self) -> list[str]:
        failures: list[str] = []
        try:
            windows = owned_windows(self.pid, visible_only=False)
        except (OSError, pywintypes.error) as exc:
            return [f"Could not enumerate owned windows: {exc}"]
        for hwnd in windows:
            try:
                _, owner = win32process.GetWindowThreadProcessId(hwnd)
                if owner == self.pid:
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except (OSError, pywintypes.error) as exc:
                if win32gui.IsWindow(hwnd):
                    failures.append(f"HWND {hwnd:#x}: {exc}")
        return failures

    def _stop_owned_process(self) -> None:
        assert self.process is not None
        process = self.process
        result = process.poll()
        failures: list[str] = []
        if result is None:
            failures = self._request_close()
            try:
                try:
                    result = process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        result = process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        result = process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired) as exc:
                detail = "; ".join([*failures, f"PID {self.pid}: {exc}"])
                raise CleanupError(detail) from exc
        self.logger.info(
            "process_stopped",
            extra={"event": "process_stopped", "pid": self.pid, "result": result},
        )
        if failures:
            raise CleanupError("; ".join(failures))

    def _cleanup(self, failure: BaseException | None) -> None:
        try:
            self._stop_owned_process()
        except Exception as cleanup_error:
            if failure is None:
                raise
            failure.add_note(f"GUI cleanup also failed: {cleanup_error}")
            self.logger.exception(
                "cleanup_failed_after_scenario_error",
                extra={"event": "cleanup_failed", "pid": self.pid,
                       "code": CleanupError.code},
            )

    def _capture_failure_uia(self, window: WindowDriver) -> None:
        try:
            nodes = window.uia_controls(max_depth=6, max_nodes=256)
            tree = [
                {
                    "index": node.index,
                    "parent_index": node.parent_index,
                    "control_type": node.control_type,
                    "visible": node.visible,
                    "enabled": node.enabled,
                    "rectangle": node.rectangle,
                }
                for node in nodes
            ]
            (self.evidence_dir / "failure-uia.json").write_text(
                json.dumps(tree, indent=2) + "\n", encoding="utf-8",
            )
        except Exception as capture_error:
            self.logger.warning(
                "failure_uia_unavailable",
                extra={"pid": self.pid, "code": type(capture_error).__name__},
            )

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self.process is None:
            return
        try:
            if isinstance(exc, Exception) and self.window is not None:
                try:
                    self.window.screenshot(self.evidence_dir / "failure.png")
                except Exception as capture_error:
                    self.logger.warning(
                        "failure_screenshot_unavailable",
                        extra={"pid": self.pid, "code": type(capture_error).__name__},
                    )
                self._capture_failure_uia(self.window)
        finally:
            self._cleanup(exc)
