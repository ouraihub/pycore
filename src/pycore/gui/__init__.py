"""Reusable, PID-safe Windows GUI black-box testing toolkit."""

from __future__ import annotations

from pycore.foundation.process import ProcessLauncher, SubprocessLauncher

from .core.contracts import (
    FrontendAdapter,
    UIAControl,
    UIASelector,
    WindowDriver,
    WindowSnapshot,
    WindowSpec,
)
from .core.errors import (
    ExitCode,
    GuiTestError,
    InteractionTimeoutError,
    ScenarioAssertionError,
    WindowNotFoundError,
)
from .core.frontend import GenericFrontend
from .core.geometry import ClientGeometry
from .runtime.session import GuiSession

__all__ = [
    "ExitCode",
    "FrontendAdapter",
    "GenericFrontend",
    "ClientGeometry",
    "GuiSession",
    "GuiTestError",
    "InteractionTimeoutError",
    "ProcessLauncher",
    "ScenarioAssertionError",
    "SubprocessLauncher",
    "UIAControl",
    "UIASelector",
    "WindowDriver",
    "WindowNotFoundError",
    "WindowSnapshot",
    "WindowSpec",
]
