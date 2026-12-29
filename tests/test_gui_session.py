"""Exercise owned process and native dialog lifetime contracts."""

from __future__ import annotations

import logging
import os
import sys
import sysconfig
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

if sys.platform != "win32" or not (3, 13) <= sys.version_info[:2] < (3, 16):
    pytest.skip("GUI tests require Windows Python 3.13 through 3.15", allow_module_level=True)

from pycore.gui import (  # noqa: E402
    InteractionTimeoutError,
    SubprocessLauncher,
    UIAControl,
    UIASelector,
    WindowSpec,
)
from pycore.gui.adapters.win32 import driver, platform  # noqa: E402
from pycore.gui.core.errors import AmbiguousWindowError, ProcessStartError  # noqa: E402
from pycore.gui.runtime.session import GuiSession, unique_window  # noqa: E402


@pytest.mark.parametrize(
    ("key", "caret"), [(platform.win32con.VK_HOME, 8), (platform.win32con.VK_END, 0)]
)
def test_shift_navigation_selects_text_with_dedicated_keys(key: int, caret: int) -> None:
    gui, c = platform.win32gui, platform.win32con
    hwnd = gui.CreateWindow(
        "Edit", "Color me", c.WS_VISIBLE | c.WS_OVERLAPPEDWINDOW | c.ES_MULTILINE,
        0, 0, 300, 100, 0, 0, 0, None,
    )
    try:
        window = driver.Win32WindowDriver(os.getpid(), hwnd)
        gui.SendMessage(hwnd, c.EM_SETSEL, caret, caret)
        window.send_key(key, shift=True)
        # Bit 24 distinguishes the dedicated key even on machines with NumLock off.
        extended = []
        while True:
            found, event = gui.PeekMessage(hwnd, c.WM_KEYDOWN, c.WM_KEYUP, c.PM_REMOVE)
            if not found:
                break
            if event[2] == key and event[3] & (1 << 24):
                extended.append(event[1])
            gui.DispatchMessage(event)
        assert extended == [c.WM_KEYDOWN, c.WM_KEYUP]
        selection = gui.SendMessage(hwnd, c.EM_GETSEL, 0, 0)
        assert (selection & 0xFFFF, selection >> 16) == (0, 8)
    finally:
        gui.DestroyWindow(hwnd)


def test_unique_window_returns_none_or_the_only_match() -> None:
    spec = WindowSpec(title="Main")
    assert unique_window([], spec, 42) is None
    assert unique_window([0x101], spec, 42) == 0x101


def test_unique_window_rejects_ambiguous_matches() -> None:
    spec = WindowSpec(title_contains="Document")
    with pytest.raises(AmbiguousWindowError, match="0x101.*0x102"):
        unique_window([0x101, 0x102], spec, 42)


class FakeProcess:
    pid = 4242

    def __init__(self, exit_code: int | None = None) -> None:
        self.exit_code = exit_code
        self.terminated = False
        self.killed = False
        self.wait_calls: list[float | None] = []

    def poll(self) -> int | None:
        return self.exit_code

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        if self.exit_code is None:
            self.exit_code = 0
        return self.exit_code

    def terminate(self) -> None:
        self.terminated = True
        self.exit_code = 1

    def kill(self) -> None:
        self.killed = True
        self.exit_code = -9


class FakeLauncher:
    def __init__(
        self,
        process: FakeProcess | None = None,
        error: OSError | None = None,
    ) -> None:
        self.process = process or FakeProcess()
        self.error = error
        self.command: list[str] | None = None
        self.cwd: Path | None = None

    def start(self, command: list[str], cwd: Path) -> FakeProcess:
        self.command = command
        self.cwd = cwd
        if self.error is not None:
            raise self.error
        return self.process



class FakeAdapter:
    name = "fake"
    main_window = WindowSpec(title="fake")
    launch_args: tuple[str, ...] = ()


def test_spawn_failure_is_reported_as_typed_error(tmp_path: Path) -> None:
    launcher = FakeLauncher(error=OSError("missing exe"))
    executable = tmp_path / "fake.exe"
    executable.touch()
    session = GuiSession(
        executable, FakeAdapter(), tmp_path / "evidence",
        logging.getLogger("test"), process_launcher=launcher,
    )
    with pytest.raises(ProcessStartError, match="missing exe"):
        session.__enter__()


def test_cleanup_waits_for_only_owned_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = FakeProcess()
    launcher = FakeLauncher(process)
    session = GuiSession(
        tmp_path / "fake.exe", FakeAdapter(), tmp_path / "evidence",
        logging.getLogger("test"), process_launcher=launcher,
    )
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr(session, "_wait_for_main_window", lambda: Mock())
    with pytest.raises(RuntimeError, match="scenario failure"), session:
        raise RuntimeError("scenario failure")
    assert process.wait_calls == [3]
    assert not process.terminated
    assert not process.killed


def test_cleanup_terminates_only_owned_process_after_wait_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SlowProcess(FakeProcess):
        def wait(self, timeout: float | None = None) -> int:
            self.wait_calls.append(timeout)
            if timeout == 3:
                import subprocess

                raise subprocess.TimeoutExpired("fake", timeout)
            self.exit_code = 1
            return self.exit_code

    process = SlowProcess()
    launcher = FakeLauncher(process)
    session = GuiSession(
        tmp_path / "fake.exe", FakeAdapter(), tmp_path / "evidence",
        logging.getLogger("test"), process_launcher=launcher,
    )
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr(session, "_wait_for_main_window", lambda: Mock())
    with session:
        pass
    assert process.terminated
    assert not process.killed
    assert process.wait_calls == [3, 2]


def test_launcher_overrides_only_the_child_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GUI_TEST_PROFILE", "parent")
    launcher = SubprocessLauncher(env_overrides={"GUI_TEST_PROFILE": "child"})
    probe = (
        "import os, pathlib; "
        "pathlib.Path('profile').write_text(os.environ['GUI_TEST_PROFILE'])"
    )
    process = launcher.start([sys.executable, "-c", probe], tmp_path)
    assert process.wait(timeout=5) == 0
    assert (tmp_path / "profile").read_text() == "child"
    assert os.environ["GUI_TEST_PROFILE"] == "parent"


def test_already_exited_process_never_requests_window_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    process = FakeProcess(exit_code=0)
    session = GuiSession(
        tmp_path / "fake.exe", FakeAdapter(), tmp_path,
        logging.getLogger("test"), process_launcher=FakeLauncher(process),
    )
    (tmp_path / "fake.exe").touch()
    monkeypatch.setattr(session, "_wait_for_main_window", lambda: Mock())
    monkeypatch.setattr(session, "_request_close", lambda: pytest.fail("PID exited"))
    with caplog.at_level(logging.INFO), session:
        pass
    assert "process_stopped" in caplog.messages


@pytest.mark.parametrize("blocked_control", ["Edit"])
def test_unresponsive_dialog_times_out_and_reaps_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked_control: str
) -> None:
    # A real Win32 child handles the selected synchronous message without returning.
    script = '''
import site
import sys
import time

site.addsitedir(sys.argv[2])
import win32api
import win32con as c
import win32gui as gui

instance = win32api.GetModuleHandle(None)
window_class = gui.WNDCLASS()
window_class.hInstance = instance
window_class.lpszClassName = "PycoreTimeoutTest"
window_class.lpfnWndProc = gui.DefWindowProc
atom = gui.RegisterClass(window_class)
parent = gui.CreateWindow(atom, "pycore timeout test", c.WS_OVERLAPPEDWINDOW,
                          0, 0, 200, 100, 0, 0, instance, None)
style = c.WS_CHILD | c.WS_VISIBLE
edit = gui.CreateWindow("Edit", "", style, 0, 0, 100, 20, parent, 0x480, instance, None)
button = gui.CreateWindow("Button", "", style, 0, 30, 100, 20,
                          parent, c.IDOK, instance, None)
handle, blocked = edit, c.WM_SETTEXT

def intercept(hwnd, message, wparam, lparam):
    if message == blocked:
        time.sleep(4)
        return 0
    return gui.CallWindowProc(previous, hwnd, message, wparam, lparam)

previous = gui.SetWindowLong(handle, c.GWL_WNDPROC, intercept)
gui.ShowWindow(parent, c.SW_SHOWNOACTIVATE)
gui.PumpMessages()
'''
    adapter = FakeAdapter()
    adapter.main_window = WindowSpec(class_name="PycoreTimeoutTest", title="pycore timeout test")
    monkeypatch.setattr(driver, "_INTERACTION_TIMEOUT", 0.25)
    # The venv's Windows launcher can start Python in a different PID.
    with (
        pytest.raises(InteractionTimeoutError) as caught,
        GuiSession(
            Path(sys.base_prefix) / "python.exe", adapter, tmp_path,
            logging.getLogger(__name__),
            args=("-c", script, blocked_control, sysconfig.get_path("purelib")),
            window_timeout=3,
        ) as session,
    ):
        assert session.window is not None
        started = time.monotonic()
        try:
            session.window.set_filename(str(tmp_path / "note.md"))
        finally:
            elapsed = time.monotonic() - started
    assert caught.value.context["step"] == (
        "set_filename" if blocked_control == "Edit" else "dialog_button"
    )
    assert elapsed < 2
    assert session.process is not None and session.process.poll() is not None


def test_find_control_by_id_ignores_control_order(monkeypatch: pytest.MonkeyPatch) -> None:
    window = object.__new__(driver.Win32WindowDriver)
    monkeypatch.setattr(window, "controls", lambda: [
        driver.DialogControl(7, "Edit", "", 0x481, False, True),
        driver.DialogControl(6, "Button", "Localized action", driver.win32con.IDOK, True, True),
        driver.DialogControl(5, "Edit", "", 0x480, True, True),
    ])
    assert window.find_control_by_id(0x480) == driver.DialogControl(
        5, "Edit", "", 0x480, True, True
    )
    assert window.find_control_by_id(driver.win32con.IDOK).hwnd == 6
    monkeypatch.setattr(window, "controls", lambda: [
        driver.DialogControl(9, "Edit", "", 0x047C, True, True),
        driver.DialogControl(10, "Button", "", driver.win32con.IDOK, True, True),
    ])
    assert window.find_control_by_id(0x047C).hwnd == 9


def test_uia_filename_edit_uses_semantic_automation_id(monkeypatch: pytest.MonkeyPatch) -> None:
    class Edit:
        handle = 55

        @staticmethod
        def is_visible() -> bool:
            return True

        @staticmethod
        def is_enabled() -> bool:
            return True

    class Combo:
        @staticmethod
        def exists(timeout: float) -> bool:
            assert timeout == 0.2
            return True

        @staticmethod
        def wrapper_object() -> Mock:
            return Mock(descendants=lambda **_: [Edit()])

    class Dialog:
        @staticmethod
        def child_window(**criteria: str) -> Combo:
            assert criteria == {"auto_id": "FileNameControlHost", "control_type": "ComboBox"}
            return Combo()

    import pywinauto

    monkeypatch.setattr(pywinauto, "Desktop", Mock(return_value=Mock(window=lambda **_: Dialog())))
    assert platform.uia_filename_edit(9) == 55


def test_uia_snapshot_is_bounded_and_semantically_selectable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = object.__new__(driver.Win32WindowDriver)
    window.pid = 42
    monkeypatch.setattr(window, "_verify_owner", lambda: None)
    nodes = [
        UIAControl(0, None, "MenuBar", "MenuBar", "Main", True, True, (0, 0, 800, 30)),
        UIAControl(1, 0, "file", "MenuItem", "File", True, True, (10, 0, 60, 30)),
        UIAControl(2, 1, "open", "MenuItem", "Open", True, True, (10, 30, 100, 60)),
        UIAControl(3, 1, "open", "MenuItem", "Open duplicate", True, True, (10, 60, 100, 90)),
    ]
    monkeypatch.setattr(window, "uia_controls", lambda **_: nodes)
    match = window.find_uia_control(UIASelector(automation_id="open", name="Open"))
    assert match.rectangle == (10, 30, 100, 60)
    assert match.parent_index == 1
    bounded = [item for item in nodes if item.index < 3]
    assert len(bounded) == 3
    assert bounded[2].parent_index == 1
    with pytest.raises(driver.ControlNotFoundError, match="Ambiguous"):
        window.find_uia_control(UIASelector(automation_id="open"))



def test_scroll_into_view_selects_unique_uia_target(monkeypatch: pytest.MonkeyPatch) -> None:
    window = object.__new__(driver.Win32WindowDriver)
    window.hwnd = 8
    invoked: list[str] = []

    class Element:
        element_info = type("Info", (), {
            "automation_id": "choice", "control_type": "ComboBox", "name": "Option"
        })()
        iface_scroll_item = type("Scroll", (), {
            "ScrollIntoView": lambda _: invoked.append("scroll")
        })()

    class Root:
        @staticmethod
        def descendants() -> list[Element]:
            return [Element()]

    desktop = type("Desktop", (), {"window": lambda *_args, **_kwargs: Root()})()
    monkeypatch.setattr(driver, "Desktop", desktop, raising=False)
    monkeypatch.setattr(window, "_verify_owner", lambda: None)
    monkeypatch.setattr("pywinauto.Desktop", lambda **_: desktop)
    window.scroll_into_view(UIASelector(control_type="ComboBox", name="Option"))
    assert invoked == ["scroll"]


def test_filename_edit_fallback_requires_one_visible_enabled_edit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = object.__new__(driver.Win32WindowDriver)
    controls = [
        driver.DialogControl(5, "ComboBox", "", 1001, True, True),
        driver.DialogControl(6, "Button", "Localized action", driver.win32con.IDOK, True, True),
        driver.DialogControl(7, "Edit", "", 1002, False, True),
    ]
    monkeypatch.setattr(window, "controls", lambda: controls)
    control_ids = {item.hwnd: item.control_id for item in controls}
    monkeypatch.setattr(driver.win32gui, "GetDlgCtrlID", lambda hwnd: control_ids[hwnd])
    monkeypatch.setattr(driver.win32gui, "IsWindowVisible", lambda hwnd: hwnd != 7)
    monkeypatch.setattr(driver.win32gui, "IsWindowEnabled", lambda _: True)
    monkeypatch.setattr(driver.win32process, "GetWindowThreadProcessId", lambda _: (3, 2))
    monkeypatch.setattr(driver.win32api, "GetCurrentThreadId", lambda: 4)
    monkeypatch.setattr(driver.win32gui, "IsChild", lambda *_: True)
    monkeypatch.setattr(driver.win32gui, "SendMessageTimeout", lambda *_: (1, 1))
    monkeypatch.setattr(driver.win32gui, "IsWindow", lambda _: False)
    controls.append(driver.DialogControl(8, "Edit", "", 1003, True, True))
    with pytest.raises(driver.ControlNotFoundError, match="candidate IDs"):
        driver._filename_control(controls)
    controls.pop()

    controls[2] = driver.DialogControl(7, "ComboBox", "", 1002, False, True)
    assert driver._filename_control(controls).hwnd == 5
    controls[0] = driver.DialogControl(5, "Edit", "", 1001, True, True)
    assert driver._filename_control(controls).hwnd == 5
    controls.append(driver.DialogControl(8, "Edit", "", 1003, True, True))
    with pytest.raises(driver.ControlNotFoundError, match="candidate IDs"):
        driver._filename_control(controls)


def test_dialog_close_uses_remaining_message_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    window = object.__new__(driver.Win32WindowDriver)
    window.hwnd = 1
    window.pid = 2
    window.logger = None
    now = 0.0

    def elapse(seconds: float) -> None:
        nonlocal now
        now += seconds

    def send(
        _hwnd: int, message: int, _wparam: int, _value: int | str, _flags: int, timeout: int
    ) -> tuple[int, int]:
        if message == driver.win32con.WM_SETTEXT:
            assert _hwnd == 5
            assert timeout == 8000
            elapse(5)
        else:
            assert message == driver.win32con.BM_CLICK and timeout == 3000
            elapse(2)
        return 1, 1

    monkeypatch.setattr(driver, "time", Mock(monotonic=lambda: now, sleep=elapse))
    monkeypatch.setattr(driver.win32process, "GetWindowThreadProcessId", lambda _: (3, 2))
    monkeypatch.setattr(driver.win32api, "GetCurrentThreadId", lambda: 4)
    monkeypatch.setattr(driver.win32gui, "IsChild", lambda *_: True)
    monkeypatch.setattr(driver.win32gui, "IsWindow", lambda _: True)
    monkeypatch.setattr(driver.win32gui, "SendMessageTimeout", send)
    control_ids = {5: 0x480, 6: driver.win32con.IDOK, 7: 0x481}
    monkeypatch.setattr(driver.win32gui, "GetDlgCtrlID", lambda hwnd: control_ids[hwnd])
    monkeypatch.setattr(driver.win32gui, "IsWindowVisible", lambda hwnd: hwnd != 7)
    monkeypatch.setattr(driver.win32gui, "IsWindowEnabled", lambda _: True)
    monkeypatch.setattr(driver.win32gui, "GetWindowRect", lambda hwnd: (0, 0, hwnd, hwnd))
    monkeypatch.setattr(window, "controls", lambda: [
        driver.DialogControl(7, "Edit", "", 0x481, False, True),
        driver.DialogControl(6, "Button", "Localized action", driver.win32con.IDOK, True, True),
        driver.DialogControl(5, "Edit", "", 0x480, True, True),
    ])
    with pytest.raises(InteractionTimeoutError) as caught:
        window.set_filename("note.md")
    assert caught.value.context["step"] == "dialog_close"
    assert now == 8.0
