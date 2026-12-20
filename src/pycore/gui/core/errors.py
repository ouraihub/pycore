"""Typed failures and stable process exit codes for GUI scenarios."""

from __future__ import annotations

from enum import IntEnum

from pycore.foundation.errors import AppError


class ExitCode(IntEnum):
    OK = 0
    SCENARIO_FAILED = 1
    CONFIGURATION_ERROR = 2
    AUTOMATION_ERROR = 3
    CLEANUP_ERROR = 4


class GuiTestError(AppError):
    """Base class for expected GUI automation failures."""

    code = "GUI_ERROR"


class ConfigurationError(GuiTestError):
    """Invalid executable, adapter, or scenario configuration."""

    code = "GUI_CONFIGURATION_ERROR"


class ProcessStartError(GuiTestError):
    """The target process could not be started."""

    code = "GUI_PROCESS_START_FAILED"


class ProcessExitedError(GuiTestError):
    """The owned process exited before the expected UI state appeared."""

    code = "GUI_PROCESS_EXITED"


class WindowNotFoundError(GuiTestError):
    """No PID-owned window matched the requested identity."""

    code = "GUI_WINDOW_NOT_FOUND"


class AmbiguousWindowError(GuiTestError):
    """More than one PID-owned window matched the requested identity."""

    code = "GUI_AMBIGUOUS_WINDOW"


class WindowOwnershipError(GuiTestError):
    """An HWND does not belong to the process created by this test run."""

    code = "GUI_WINDOW_OWNERSHIP_ERROR"


class FocusError(GuiTestError):
    """The owned window did not receive foreground focus."""

    code = "GUI_FOCUS_FAILED"


class ControlNotFoundError(GuiTestError):
    """A native dialog control was not found by its class and label."""

    code = "GUI_CONTROL_NOT_FOUND"


class InteractionError(GuiTestError):
    """An input action did not target the owned window."""

    code = "GUI_INTERACTION_FAILED"


class InteractionTimeoutError(InteractionError):
    """The target did not complete an interaction before its deadline."""

    code = "GUI_INTERACTION_TIMEOUT"


class ScenarioAssertionError(GuiTestError):
    """A consumer-visible or filesystem assertion failed."""

    code = "GUI_ASSERTION_FAILED"


class CleanupError(GuiTestError):
    """The process owned by this run could not be shut down."""

    code = "GUI_CLEANUP_FAILED"
