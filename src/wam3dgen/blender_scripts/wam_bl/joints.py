"""Joint estimation: from the mesh shape, refined by MediaPipe keypoints on a pixel-exact front render."""

from __future__ import annotations

import numpy as np
from mathutils import Vector

from .common import log
from .limbs import snap_knee_depth


def core_width(V, z0, z1, x0, binw):
    """Width of the contiguous run of occupied x-bins around x0 in a z slab."""
    s = V[(V[:, 2] >= z0) & (V[:, 2] < z1)]
    if len(s) == 0:
        return 0.0, x0, x0
    bins = np.floor((s[:, 0] - x0) / binw).astype(int)
    occ = set(bins.tolist())
    lo = hi = 0
    if 0 not in occ and -1 not in occ:
        return 0.0, x0, x0
    while (lo - 1) in occ or (lo - 2) in occ:
        lo -= 1
    while (hi + 1) in occ or (hi + 2) in occ:
        hi += 1
    return (hi - lo + 1) * binw, x0 + lo * binw, x0 + (hi + 1) * binw


def estimate_joints(V):
    H = float(V[:, 2].max())
    x0 = float(np.median(V[:, 0]))
    J = {"H": H}

    # Legs: two clusters in a lower-leg slab.
    s = V[(V[:, 2] > 0.05 * H) & (V[:, 2] < 0.13 * H)]
    xl = float(np.median(s[s[:, 0] > x0, 0])) if np.any(s[:, 0] > x0) else x0 + 0.07 * H
    xr = float(np.median(s[s[:, 0] < x0, 0])) if np.any(s[:, 0] < x0) else x0 - 0.07 * H
    leg_y = float(np.median(s[:, 1]))
    x0 = (xl + xr) / 2
    d = max(xl - xr, 0.04 * H)

    # Crotch: first height where the space between the legs, at the legs'
    # depth centre, has surface (loincloths/capes sit in front/behind it).
    crotch = None
    for z in np.arange(0.18 * H, 0.62 * H, 0.008 * H):
        m = (
            (V[:, 2] >= z)
            & (V[:, 2] < z + 0.012 * H)
            & (np.abs(V[:, 0] - x0) < 0.18 * d)
            & (np.abs(V[:, 1] - leg_y) < 0.025 * H)
        )
        if m.sum() >= 3:
            crotch = float(z)
            break
    if crotch is None:
        crotch = 0.45 * H
    crotch = float(np.clip(crotch, 0.24 * H, 0.56 * H))
    hip_z = crotch + 0.03 * H
    log(f"legs at x={xl - x0:+.3f}/{xr - x0:+.3f}, crotch {crotch / H:.2f}H")

    # Neck: walking up from the chest, the first slab whose core width drops
    # well below the widest (shoulder) width seen so far.
    binw = 0.012 * H
    wmax, zmax, neck = 0.0, hip_z, None
    for z in np.arange(hip_z + 0.15 * (H - hip_z), H - 0.05 * H, 0.01 * H):
        w, _, _ = core_width(V, z, z + 0.012 * H, x0, binw)
        if w > wmax:
            wmax, zmax = w, float(z)
        elif wmax > 0 and w < 0.58 * wmax and z > zmax + 0.02 * H:
            neck = float(z)
            break
    if neck is None:
        neck = hip_z + 0.70 * (H - hip_z)
    neck = float(np.clip(neck, hip_z + 0.30 * (H - hip_z), H - 0.08 * H))
    sh_z = max(zmax, neck - 0.05 * H) if zmax < neck else neck - 0.04 * H
    sh_z = float(np.clip(sh_z, neck - 0.09 * H, neck - 0.02 * H))

    # Hands: outermost points on each side between thigh and shoulder height,
    # at roughly the body's depth (capes hang behind).
    zlo, zhi = max(0.18 * H, hip_z - 0.30 * H), sh_z - 0.04 * H
    band = V[(V[:, 2] > zlo) & (V[:, 2] < zhi) & (np.abs(V[:, 1] - leg_y) < 0.12 * H)]
    hands = {}
    for side, sgn in (("L", 1), ("R", -1)):
        b = band[(band[:, 0] - x0) * sgn > 0]
        if len(b) == 0:
            hands[side] = Vector((x0 + sgn * 0.25 * H, leg_y, hip_z))
            continue
        ext = (b[:, 0] - x0) * sgn
        tip = b[ext > ext.max() - 0.05 * H]
        hands[side] = Vector(tip.mean(axis=0))

    sh_half = float(np.clip(0.36 * wmax, 0.06 * H, 0.15 * H))
    J.update(dict(x0=x0, leg_y=leg_y, xl=xl, xr=xr, hip_z=hip_z, neck=neck, sh_z=sh_z, sh_half=sh_half, hands=hands))
    log(
        f"hip {hip_z / H:.2f}H, shoulders {sh_z / H:.2f}H (half-width {sh_half / H:.2f}H), "
        f"neck {neck / H:.2f}H, hands z {hands['L'].z / H:.2f}/{hands['R'].z / H:.2f}H"
    )
    return J


def depth_at(V, x, z, r):
    """Depth centre of the surface around world (x, z): middle of front and back."""
    m = (V[:, 0] - x) ** 2 + (V[:, 2] - z) ** 2 < r * r
    if m.sum() < 4:
        return None
    ys = V[m, 1]
    return float((np.percentile(ys, 5) + np.percentile(ys, 95)) / 2)


def apply_keypoints(J, V, kp):
    """Replace heuristic joints with MediaPipe ones (world x/z) where confident."""
    H = J["H"]
    pts = {}
    for name, (x, z, vis) in kp.items():
        if vis < 0.5:
            continue
        y = depth_at(V, x, z, 0.04 * H)
        if y is None or name.startswith("hip."):
            # Hip-height depth is skewed by bags, capes and tails; the ankles aren't.
            y = J["leg_y"]
        pts[name] = Vector((x, y, z))
    for side in "LR":
        if all(f"{j}.{side}" in pts for j in ("knee", "hip", "ankle")):
            k, h, a = pts[f"knee.{side}"], pts[f"hip.{side}"], pts[f"ankle.{side}"]
            y = snap_knee_depth(h.y, h.z, k.y, k.z, a.y, a.z, H)
            if abs(y - k.y) > 0.01 * H:
                log(f"knee.{side} depth snapped {k.y:+.3f} -> {y:+.3f} m (cape/skirt behind the legs)")
                pts[f"knee.{side}"] = Vector((k.x, y, k.z))
    need = ("hip.L", "hip.R", "shoulder.L", "shoulder.R")
    if not all(n in pts for n in need):
        log(f"pose: only {len(pts)} confident joints, using shape estimates")
        return
    J["kp"] = pts
    hip_z = (pts["hip.L"].z + pts["hip.R"].z) / 2
    sh_z = (pts["shoulder.L"].z + pts["shoulder.R"].z) / 2
    if "nose" in pts and pts["nose"].z > sh_z:
        neck = sh_z + 0.35 * (pts["nose"].z - sh_z)
    else:
        neck = sh_z + 0.05 * H
    J["x0"] = (pts["hip.L"].x + pts["hip.R"].x) / 2
    J["hip_z"], J["sh_z"], J["neck"] = hip_z, sh_z, neck
    log(f"pose: {len(pts)} confident joints; hip {hip_z / H:.2f}H, shoulders {sh_z / H:.2f}H, neck {neck / H:.2f}H")


def pixels_to_world(kp_px, cam):
    out = {}
    s, res = cam["ortho_scale"], cam["res"]
    for n, (px, py, vis) in kp_px.items():
        out[n] = (cam["cx"] + (px / res - 0.5) * s, cam["cz"] + (0.5 - py / res) * s, vis)
    return out
