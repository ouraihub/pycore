from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

if sys.platform != "win32" or sys.version_info[:2] != (3, 13):
    pytest.skip("GUI tests require Windows Python 3.13", allow_module_level=True)

from pycore.gui.adapters.win32.driver import Win32WindowDriver  # noqa: E402
from pycore.gui.diagnostics.logging import JsonLinesFormatter  # noqa: E402


def test_driver_records_structured_interaction_details(tmp_path: Path) -> None:
    log_path = tmp_path / "run.jsonl"
    logger = logging.getLogger(f"driver-test-{tmp_path.name}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(JsonLinesFormatter())
    logger.addHandler(handler)
    try:
        driver = object.__new__(Win32WindowDriver)
        driver.pid = 42
        driver.hwnd = 0x101
        driver.logger = logger
        driver._step("click_client", x=10, y=20, filename="private file")
    finally:
        logger.removeHandler(handler)
        handler.close()

    event = json.loads(log_path.read_text(encoding="utf-8"))
    assert event["event"] == "interaction"
    assert event["pid"] == 42
    assert event["hwnd"] == 0x101
    assert event["step"] == "click_client"
    assert event["details"] == {"x": 10, "y": 20}
