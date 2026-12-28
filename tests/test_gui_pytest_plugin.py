from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

if sys.platform != "win32" or not (3, 13) <= sys.version_info[:2] < (3, 16):
    pytest.skip("GUI tests require Windows Python 3.13 through 3.15", allow_module_level=True)

from pycore.gui import (  # noqa: E402
    GenericFrontend,
    GuiSession,
    UIAControl,
    WindowSnapshot,
    WindowSpec,
)
from pycore.gui.core.errors import CleanupError, WindowNotFoundError  # noqa: E402
from pycore.gui.testing.pytest_plugin import GuiSessionFactory  # noqa: E402


@pytest.mark.parametrize("phase", ["window", "baseline", "assertion"])
@pytest.mark.parametrize("cleanup_error", [False, True])
def test_fixture_preserves_failure_and_closes_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str, cleanup_error: bool
) -> None:
    executable = tmp_path / "fake.exe"
    executable.touch()
    evidence = tmp_path / "evidence"
    frontend = GenericFrontend("fake", WindowSpec(title="fake"))
    process = Mock(pid=4242, poll=Mock(return_value=None), wait=Mock(return_value=0))
    launcher = Mock(start=Mock(return_value=process))
    window = Mock()
    snapshot = WindowSnapshot(
        4242, 1, "fake", "test", (0, 0, 1, 1), (0, 0, 1, 1), 96
    )

    def screenshot(path: Path) -> WindowSnapshot:
        assert not process.wait.called, "evidence must be captured before cleanup"
        if phase == "baseline":
            raise OSError("capture failed")
        path.write_bytes(path.stem.encode("ascii"))
        return snapshot

    window.screenshot.side_effect = screenshot

    def uia_controls(*, max_depth: int, max_nodes: int) -> list[UIAControl]:
        assert not process.wait.called, "UIA evidence must be captured before cleanup"
        assert (max_depth, max_nodes) == (6, 256)
        if cleanup_error:
            raise OSError("private provider text")
        return [UIAControl(0, None, "private-id", "Edit", "private-name", True, False,
                           (1, 2, 3, 4))]

    window.uia_controls.side_effect = uia_controls

    def find_window(_session: GuiSession) -> Mock:
        if phase == "window":
            raise WindowNotFoundError("window missing")
        return window

    monkeypatch.setattr(GuiSession, "_wait_for_main_window", find_window)
    monkeypatch.setattr(GuiSession, "_request_close", lambda _: [])
    if cleanup_error:
        process.wait.side_effect = OSError("cannot wait")
    expected = {
        "window": (WindowNotFoundError, "window missing"),
        "baseline": (OSError, "capture failed"),
        "assertion": (AssertionError, "business failed"),
    }
    failure_type, message = expected[phase]
    with (
        pytest.raises(failure_type, match=message) as caught,
        GuiSessionFactory()(
            executable, frontend, evidence_dir=evidence, process_launcher=launcher,
        ),
    ):
        assert (evidence / "baseline.png").read_bytes() == b"baseline"
        raise AssertionError("business failed")

    log = evidence / "run.jsonl"
    # Windows cannot rename this file while the FileHandler still has it open.
    closed_log = log.rename(evidence / "closed.jsonl")
    records = [json.loads(line) for line in closed_log.read_text("utf-8").splitlines()]
    if phase == "assertion":
        assert (evidence / "failure.png").read_bytes() == b"failure"
    else:
        assert not (evidence / "failure.png").exists()
    if phase == "baseline":
        assert any(record["event"] == "failure_screenshot_unavailable" for record in records)
    tree = evidence / "failure-uia.json"
    if phase == "window":
        assert not tree.exists()
        window.uia_controls.assert_not_called()
    elif cleanup_error:
        assert not tree.exists()
        event = next(record for record in records if record["event"] == "failure_uia_unavailable")
        assert event["code"] == "OSError"
        assert "private provider text" not in json.dumps(event)
    else:
        assert json.loads(tree.read_text("utf-8")) == [{
            "index": 0, "parent_index": None, "control_type": "Edit",
            "visible": True, "enabled": False, "rectangle": [1, 2, 3, 4],
        }]
    trace_ids = {record["trace_id"] for record in records}
    assert len(trace_ids) == 1
    assert len(trace_ids.pop()) == 32
    if cleanup_error:
        assert any(record["event"] == "cleanup_failed" for record in records)
        assert "cannot wait" in caught.value.__notes__[0]
    else:
        assert any(record["event"] == "process_stopped" for record in records)
        assert not hasattr(caught.value, "__notes__")


def test_cleanup_failure_is_reported_without_a_business_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "fake.exe"
    executable.touch()
    process = Mock(pid=4242, poll=Mock(return_value=None))
    process.wait.side_effect = OSError("cannot wait")
    launcher = Mock(start=Mock(return_value=process))
    monkeypatch.setattr(GuiSession, "_wait_for_main_window", lambda _: Mock())
    monkeypatch.setattr(GuiSession, "_request_close", lambda _: [])
    with (
        pytest.raises(CleanupError, match="cannot wait"),
        GuiSessionFactory()(
            executable, GenericFrontend("fake", WindowSpec(title="fake")),
            evidence_dir=tmp_path, process_launcher=launcher,
        ),
    ):
        pass
