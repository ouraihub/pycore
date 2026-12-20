from __future__ import annotations

import pytest

from pycore.gui import ClientGeometry


def test_design_point_scales_to_physical_dpi() -> None:
    geometry = ClientGeometry(1009, 696, 120)
    assert geometry.from_design(96, 48) == (120, 60)


def test_fractional_point_uses_current_client_size() -> None:
    geometry = ClientGeometry(1009, 696, 120)
    assert geometry.from_fraction(0.5, 0.25) == (504, 174)


def test_point_validation_rejects_outside_client() -> None:
    geometry = ClientGeometry(1009, 696, 120)
    with pytest.raises(ValueError):
        geometry.require_inside(1009, 0)
