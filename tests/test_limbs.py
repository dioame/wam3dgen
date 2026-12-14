"""Unit tests for limb depth helpers (pure floats, no Blender)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

LIMBS_PATH = Path(__file__).resolve().parents[1] / "src" / "wam3dgen" / "blender_scripts" / "wam_bl" / "limbs.py"
_spec = importlib.util.spec_from_file_location("wam_bl_limbs", LIMBS_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
snap_knee_depth = _mod.snap_knee_depth

H = 1.8


def _line(hip_y, hip_z, knee_z, ankle_y, ankle_z):
    t = min(max((hip_z - knee_z) / max(hip_z - ankle_z, 1e-6), 0.0), 1.0)
    return hip_y + t * (ankle_y - hip_y)


def test_knee_pulled_back_by_cape_clamps_forward():
    # dark_pendukz: cape behind the legs dragged the measured knee to +0.174.
    line = _line(0.0, 0.870, 0.495, -0.041, 0.126)
    got = snap_knee_depth(0.0, 0.870, 0.174, 0.495, -0.041, 0.126, H)
    assert got == pytest.approx(line + 0.01 * H)
    assert got < 0.02


def test_knee_slightly_forward_kept():
    hip_y, hip_z, ankle_y, ankle_z = 0.0, 0.9, -0.04, 0.13
    knee_z = 0.5
    line = _line(hip_y, hip_z, knee_z, ankle_y, ankle_z)
    got = snap_knee_depth(hip_y, hip_z, line - 0.02, knee_z, ankle_y, ankle_z, H)
    assert got == pytest.approx(line - 0.02)


def test_knee_far_forward_clamps_back():
    hip_y, hip_z, ankle_y, ankle_z = 0.0, 0.9, -0.04, 0.13
    knee_z = 0.5
    line = _line(hip_y, hip_z, knee_z, ankle_y, ankle_z)
    got = snap_knee_depth(hip_y, hip_z, line - 0.2, knee_z, ankle_y, ankle_z, H)
    assert got == pytest.approx(line - 0.03 * H)


def test_degenerate_vertical_leg():
    # hip_z == ankle_z: no line to interpolate, still returns a finite clamped value.
    assert snap_knee_depth(0.0, 0.5, 0.1, 0.3, 0.0, 0.5, H) == pytest.approx(0.01 * H)
