"""DPI-aware client geometry shared by GUI black-box scenarios."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ClientGeometry:
    """Physical client coordinates and the monitor DPI at capture time."""

    width: int
    height: int
    dpi: int

    @property
    def scale(self) -> float:
        if self.dpi <= 0:
            raise ValueError("DPI must be positive")
        return self.dpi / 96.0

    def from_design(self, x: float, y: float, *, design_dpi: int = 96) -> tuple[int, int]:
        """Scale a design-space point into current physical client pixels."""
        if design_dpi <= 0:
            raise ValueError("Design DPI must be positive")
        return round(x * self.dpi / design_dpi), round(y * self.dpi / design_dpi)

    def from_fraction(self, x: float, y: float) -> tuple[int, int]:
        """Resolve a point expressed as a fraction of the client rectangle."""
        if not 0 <= x <= 1 or not 0 <= y <= 1:
            raise ValueError("Fractional coordinates must be between zero and one")
        return round(x * self.width), round(y * self.height)

    def require_inside(self, x: int, y: int) -> tuple[int, int]:
        """Validate a client point before sending input to a window."""
        if not 0 <= x < self.width or not 0 <= y < self.height:
            raise ValueError(f"Point {(x, y)} outside {self.width}x{self.height}")
        return x, y
