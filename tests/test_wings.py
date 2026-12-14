"""Unit tests for automatic wing-bone detection (pure numpy, no Blender required)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

WINGS_PATH = Path(__file__).resolve().parents[1] / "src" / "wam3dgen" / "blender_scripts" / "wam_bl" / "wings.py"
_spec = importlib.util.spec_from_file_location("wam_bl_wings", WINGS_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
detect_wing_bones = _mod.detect_wing_bones


def _base_joints(H: float = 1.8) -> dict:
    return {
        "H": H,
        "x0": 0.0,
        "leg_y": 0.0,
        "sh_z": 0.75 * H,
        "sh_half": 0.15 * H,
    }


def _torso_cloud(H: float = 1.8) -> np.ndarray:
    rng = np.random.default_rng(42)
    n = 400
    x = rng.uniform(-0.15 * H, 0.15 * H, n)
    y = rng.uniform(-0.08 * H, 0.08 * H, n)
    z = rng.uniform(0.0, H, n)
    return np.stack([x, y, z], axis=1)


def test_detect_wings_absent_on_plain_humanoid():
    V = _torso_cloud(1.8)
    assert detect_wing_bones(V, _base_joints(1.8)) is None


def test_detect_wings_present_on_symmetric_winged_character():
    H = 1.8
    rng = np.random.default_rng(7)
    torso = _torso_cloud(H)

    # Symmetric back wings extending out to ±0.42*H behind torso (+Y)
    wing_l = np.stack(
        [
            rng.uniform(0.20 * H, 0.42 * H, 120),
            rng.uniform(0.08 * H, 0.22 * H, 120),
            rng.uniform(0.58 * H, 0.92 * H, 120),
        ],
        axis=1,
    )
    wing_r = wing_l.copy()
    wing_r[:, 0] *= -1.0

    V = np.vstack([torso, wing_l, wing_r])
    bones = detect_wing_bones(V, _base_joints(H))
    assert bones is not None
    assert set(bones.keys()) == {"wing_l_01", "wing_l_02", "wing_r_01", "wing_r_02"}

    # Left wing extends toward +X, right wing toward -X
    assert bones["wing_l_01"][1][0] > bones["wing_l_01"][0][0]
    assert bones["wing_l_02"][1][0] > bones["wing_l_02"][0][0]
    assert bones["wing_r_01"][1][0] < bones["wing_r_01"][0][0]
    assert bones["wing_r_02"][1][0] < bones["wing_r_02"][0][0]


def test_detect_wings_ignores_single_sided_weapon():
    H = 1.8
    rng = np.random.default_rng(9)
    torso = _torso_cloud(H)
    # Only one side protrudes (e.g. a wide weapon/cape on +X)
    one_side = np.stack(
        [
            rng.uniform(0.20 * H, 0.45 * H, 120),
            rng.uniform(0.08 * H, 0.20 * H, 120),
            rng.uniform(0.60 * H, 0.90 * H, 120),
        ],
        axis=1,
    )
    V = np.vstack([torso, one_side])
    assert detect_wing_bones(V, _base_joints(H)) is None
