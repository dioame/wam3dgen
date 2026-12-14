"""Unit tests for the sculpt-detail bump parameters (pure maths, no Blender)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCULPT_PATH = Path(__file__).resolve().parents[1] / "src" / "wam3dgen" / "blender_scripts" / "wam_bl" / "sculpt.py"
_spec = importlib.util.spec_from_file_location("wam_bl_sculpt", SCULPT_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
detail_params = _mod.detail_params


def test_values_positive_and_scale_with_size():
    for size in (0.5, 1.0, 3.0):
        p = detail_params(size)
        assert p["relief_distance"] > 0
        assert p["micro_distance"] > 0
        assert p["fine_scale"] > 0
        assert p["wear_scale"] > 0
    big = detail_params(2.0)
    small = detail_params(1.0)
    # Bump distances grow with the mesh so the relief reads at any size...
    assert big["relief_distance"] == 2.0 * small["relief_distance"]
    assert big["micro_distance"] == 2.0 * small["micro_distance"]
    # ...while noise scales shrink so the world-space grain stays the same.
    assert big["fine_scale"] == small["fine_scale"] / 2.0
    assert big["wear_scale"] == small["wear_scale"] / 2.0


def test_strengths_scale_distances():
    p = detail_params(1.0, sculpt=2.0, micro=0.5)
    base = detail_params(1.0)
    assert p["relief_distance"] == 2.0 * base["relief_distance"]
    assert p["micro_distance"] == 0.5 * base["micro_distance"]


def test_zero_strength_disables_each_layer():
    p = detail_params(1.0, sculpt=0.0)
    assert p["relief_distance"] == 0.0
    assert p["micro_distance"] > 0
    p = detail_params(1.0, micro=0.0)
    assert p["micro_distance"] == 0.0
    assert p["relief_distance"] > 0


def test_fine_grain_is_much_smaller_than_wear():
    p = detail_params(1.0)
    assert p["fine_scale"] > p["wear_scale"]
