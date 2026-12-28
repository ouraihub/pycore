"""Public protocols and immutable values used by GUI test scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from .geometry import ClientGeometry


@dataclass(frozen=True)
class WindowSpec:
    class_name: str | None = None
    title: str | None = None
    title_contains: str | None = None


@dataclass(frozen=True)
class WindowSnapshot:
    pid: int
    hwnd: int
    title: str
    class_name: str
    window_rect: tuple[int, int, int, int]
    client_rect: tuple[int, int, int, int]
    dpi: int


@dataclass(frozen=True)
class DialogControl:
    hwnd: int
    class_name: str
    text: str
    control_id: int
    visible: bool
    enabled: bool


@dataclass(frozen=True)
class UIAControl:
    index: int
    parent_index: int | None
    automation_id: str
    control_type: str
    name: str
    visible: bool
    enabled: bool
    rectangle: tuple[int, int, int, int]


@dataclass(frozen=True)
class UIASelector:
    automation_id: str | None = None
    control_type: str | None = None
    name: str | None = None


@runtime_checkable
class WindowDriver(Protocol):
    """Operations a scenario may perform on one verified owned window."""

    def snapshot(self) -> WindowSnapshot: ...
    def geometry(self) -> ClientGeometry: ...
    def client_point(self, x: float, y: float) -> tuple[int, int]: ...
    def focus(self) -> None: ...
    def maximize(self) -> None: ...
    def resize_client(self, width: int, height: int) -> WindowSnapshot: ...
    def click_client(self, x: int, y: int) -> None: ...
    def hover_client(self, x: int, y: int) -> None: ...
    def send_key(
        self,
        virtual_key: int,
        *,
        ctrl: bool = False,
        shift: bool = False,
        alt: bool = False,
    ) -> None: ...
    def type_text(self, text: str, *, replace: bool = False) -> None: ...
    def type_ascii(self, text: str) -> None: ...
    def screenshot(self, path: Path) -> WindowSnapshot: ...
    def controls(self) -> list[DialogControl]: ...
    def find_control_by_id(self, control_id: int) -> DialogControl: ...
    def uia_controls(self, *, max_depth: int = 8, max_nodes: int = 4096) -> list[UIAControl]: ...
    def find_uia_control(self, selector: UIASelector) -> UIAControl: ...
    def wait_for_uia_control(
        self,
        selector: UIASelector,
        *,
        timeout: float = 3.0,
        poll_interval: float = 0.05,
    ) -> UIAControl: ...
    def click_uia(self, selector: UIASelector) -> None: ...
    def scroll_into_view(self, selector: UIASelector) -> None: ...
    def click_control(self, text: str, *, class_name: str | None = None) -> None: ...
    def focus_control(self, text: str, *, class_name: str | None = None) -> None: ...
    def set_filename(self, filename: str, *, cancel: bool = False) -> None:
        """Submit or cancel the dialog; raise InteractionTimeoutError on deadline."""
        ...


@runtime_checkable
class FrontendAdapter(Protocol):
    """Frontend identity used to bind a scenario to its owned main window."""

    name: str
    main_window: WindowSpec
    launch_args: tuple[str, ...]
