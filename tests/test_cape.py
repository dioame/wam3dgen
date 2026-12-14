"""Unit tests for cape bone detection and weight blending (pure numpy, no Blender)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

CAPE_PATH = Path(__file__).resolve().parents[1] / "src" / "wam3dgen" / "blender_scripts" / "wam_bl" / "cape.py"
_spec = importlib.util.spec_from_file_location("wam_bl_cape", CAPE_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
detect_cape_bones = _mod.detect_cape_bones
cape_weights = _mod.cape_weights


def _J(H=1.8):
    return {"H": H, "x0": 0.0, "leg_y": 0.0, "hip_z": 0.50 * H, "sh_z": 0.75 * H, "sh_half": 0.15 * H, "neck": 0.80 * H}


def _body(H=1.8, n=3000):
    """Slim cylinder body (no cloth behind the legs)."""
    rng = np.random.default_rng(1)
    th = rng.uniform(0, 2 * np.pi, n)
    r = 0.04 * H
    return np.stack([r * np.cos(th), r * np.sin(th), rng.uniform(0, H, n)], axis=1)


def _sheet(H=1.8, n=2500):
    """Curved cape sheet: shoulders to calves, hanging ~0.11H behind the legs."""
    rng = np.random.default_rng(2)
    x = rng.uniform(-0.16 * H, 0.16 * H, n)
    z = rng.uniform(0.06 * H, 0.72 * H, n)
    y = 0.09 * H + 0.05 * H * (x / (0.16 * H)) ** 2 + rng.uniform(-0.005 * H, 0.005 * H, n)
    return np.stack([x, y, z], axis=1)


def test_detect_cape_none_without_sheet():
    V = _body()
    assert detect_cape_bones(V, _J()) is None


def test_detect_cape_finds_grid():
    H = 1.8
    V = np.vstack([_body(H), _sheet(H)])
    bones = detect_cape_bones(V, _J(H), cols=5, segs=4)
    assert bones is not None
    assert len(bones) == 5 * 4
    assert set(bones) == {f"cape_{c}_{s}" for c in range(5) for s in range(1, 5)}
    for c in range(5):
        for s in range(1, 5):
            h, t = bones[f"cape_{c}_{s}"]
            # top -> down ordering, behind the legs, inside the sheet's x span
            assert h[2] > t[2]
            assert h[1] > 0.05 * H and t[1] > 0.05 * H
            assert -0.17 * H < h[0] < 0.17 * H
        # chain continuity: head of bone s is the tail of bone s-1
        assert np.allclose(bones[f"cape_{c}_{s}"][0], bones[f"cape_{c}_{s - 1}"][1])
    # c = 0 at the character's left (+X)
    assert bones["cape_0_1"][0][0] > 0 > bones["cape_4_1"][0][0]


def _existing(V):
    names = ["pelvis", "thigh_l", "thigh_r", "spine_03", "upperarm_l", "upperarm_r"]
    W = np.zeros((len(V), len(names)))
    W[:, 0] = 1.0  # everything on the pelvis by default
    return names, W


def test_cape_weights_blend():
    H = 1.8
    body, sheet = _body(H), _sheet(H)
    V = np.vstack([body, sheet])
    J = _J(H)
    bones = detect_cape_bones(V, J)
    names, W = cape_weights(V, J, bones, _existing(V))
    cape_idx = [i for i, n in enumerate(names) if n.startswith("cape_")]
    assert len(cape_idx) == 20

    # Rows still sum to 1.
    assert np.allclose(W.sum(axis=1), 1.0)

    # Front-facing body verts (y <= 0) keep their original pelvis weight.
    front = np.where(V[:, 1] <= 0.0)[0]
    assert len(front) > 0
    assert np.allclose(W[front][:, cape_idx], 0.0)

    # Sheet-bottom verts are ~fully cape-skinned.
    sheet_i = np.arange(len(body), len(V))
    low = sheet_i[V[sheet_i, 2] < J["hip_z"] - 0.1 * H]
    cape_sum = W[np.ix_(low, cape_idx)].sum(axis=1)
    assert cape_sum.min() > 0.9

    # Vertical ramp: verts near the attachment line keep little cape weight.
    top = sheet_i[V[sheet_i, 2] > 0.72 * H - 0.01 * H]
    assert W[np.ix_(top, cape_idx)].sum(axis=1).max() < 0.6


def test_cape_weights_arm_exclusion():
    H = 1.8
    sheet = _sheet(H)
    body = _body(H)
    # An arm-like strip barely behind leg depth: a cape must NOT steal these.
    rng = np.random.default_rng(3)
    strip = np.stack(
        [
            rng.uniform(-0.10 * H, 0.10 * H, 400),
            rng.uniform(0.03 * H, 0.05 * H, 400),
            rng.uniform(0.30 * H, 0.60 * H, 400),
        ],
        axis=1,
    )
    V = np.vstack([body, sheet, strip])
    J = _J(H)
    bones = detect_cape_bones(V, J)
    names, W0 = _existing(V)
    n_body, n_sheet = len(body), len(sheet)
    # Sheet on spine, the shallow strip dominated by an arm bone.
    W0[n_body : n_body + n_sheet, :] = 0
    W0[n_body : n_body + n_sheet, names.index("spine_03")] = 1.0
    W0[n_body + n_sheet :, :] = 0
    W0[n_body + n_sheet :, names.index("upperarm_l")] = 1.0
    names, W = cape_weights(V, J, bones, (names, W0))
    cape_idx = [i for i, n in enumerate(names) if n.startswith("cape_")]
    strip_i = np.arange(n_body + n_sheet, len(V))
    assert W[np.ix_(strip_i, cape_idx)].sum(axis=1).max() < 0.1
    # The deep sheet (y > leg_y + 0.12H) can leave the arm too.
    W0[n_body + n_sheet :, :] = 0
    W0[n_body : n_body + n_sheet, :] = 0
    W0[n_body : n_body + n_sheet, names.index("upperarm_l")] = 1.0
    names, W = cape_weights(V, J, bones, (names, W0))
    deep = np.arange(n_body, n_body + n_sheet)
    deep = deep[(V[deep, 1] > 0.13 * H) & (V[deep, 2] < J["hip_z"])]
    assert W[np.ix_(deep, cape_idx)].sum(axis=1).min() > 0.7
