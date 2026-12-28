"""Contract tests for bounded semantic GUI waits."""

from __future__ import annotations

import sys
import time

import pytest

if sys.platform != "win32" or sys.version_info[:2] != (3, 13):
    pytest.skip("GUI tests require Windows Python 3.13", allow_module_level=True)

from pycore.gui.adapters.win32.driver import Win32WindowDriver
from pycore.gui.core.contracts import UIASelector
from pycore.gui.core.errors import ControlNotFoundError, InteractionTimeoutError


class _FakeDriver:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = iter(outcomes)
        self.calls = 0

    def _verify_owner(self) -> None:
        return

    def find_uia_control(self, selector: UIASelector) -> object:
        self.calls += 1
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_wait_for_uia_control_retries_only_until_available() -> None:
    driver = _FakeDriver([
        ControlNotFoundError("not ready"),
        "control",
    ])
    result = Win32WindowDriver.wait_for_uia_control(
        driver, UIASelector(name="Ready"), timeout=0.2, poll_interval=0.001
    )
    assert result == "control"
    assert driver.calls == 2


def test_wait_for_uia_control_has_a_bounded_timeout() -> None:
    driver = _FakeDriver([ControlNotFoundError("not ready")] * 100)
    started = time.monotonic()
    with pytest.raises(InteractionTimeoutError, match="did not become available"):
        Win32WindowDriver.wait_for_uia_control(
            driver, UIASelector(name="Missing"), timeout=0.02, poll_interval=0.001
        )
    assert time.monotonic() - started < 0.5
