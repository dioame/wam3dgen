"""Wing bone auto-detection (pure numpy) and procedural wing-flap animation (Blender)."""

from __future__ import annotations

import math

import numpy as np

WING_BONES = ("wing_l_01", "wing_l_02", "wing_r_01", "wing_r_02")


def detect_wing_bones(
    V: np.ndarray, J: dict
) -> dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] | None:
    """Detect symmetric back wings on a mesh and return 2-bone-per-wing (head, tail) coords.

    Returns ``None`` if the mesh does not have clear symmetric lateral wings behind the torso.
    Coordinates are plain 3-tuples so unit tests can import this without Blender.
    """
    H = float(J["H"])
    x0 = float(J["x0"])
    leg_y = float(J["leg_y"])
    sh_z = float(J["sh_z"])
    sh_half = float(J["sh_half"])

    z_min = sh_z - 0.22 * H
    z_max = H * 1.02
    y_back_min = leg_y + 0.025 * H
    x_lat_min = sh_half + 0.07 * H

    base_mask = (V[:, 2] >= z_min) & (V[:, 2] <= z_max) & (V[:, 1] >= y_back_min)
    left_pts = V[base_mask & (V[:, 0] >= x0 + x_lat_min)]
    right_pts = V[base_mask & (V[:, 0] <= x0 - x_lat_min)]

    if len(left_pts) < 30 or len(right_pts) < 30:
        return None

    l_span = float(np.percentile(left_pts[:, 0] - x0, 96))
    r_span = float(np.percentile(x0 - right_pts[:, 0], 96))
    min_span = sh_half + 0.13 * H
    if l_span < min_span or r_span < min_span:
        return None

    # Require reasonably symmetric wings (avoids single-sided weapons/shields)
    if min(l_span, r_span) / max(l_span, r_span) < 0.55:
        return None

    # Find torso back surface depth near shoulder height for wing root placement
    torso_back = V[
        (V[:, 2] >= sh_z - 0.12 * H)
        & (V[:, 2] <= sh_z + 0.06 * H)
        & (np.abs(V[:, 0] - x0) <= 0.10 * H)
        & (V[:, 1] >= leg_y)
    ]
    y_root = float(np.percentile(torso_back[:, 1], 75)) if len(torso_back) > 5 else leg_y + 0.07 * H
    z_root = sh_z - 0.02 * H

    bones: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}
    for s, sgn, pts in (("l", 1.0, left_pts), ("r", -1.0, right_pts)):
        lat = sgn * (pts[:, 0] - x0)
        tip_lat = float(np.percentile(lat, 95))
        mid_lat = 0.5 * (0.06 * H + tip_lat)

        mid_band = pts[np.abs(lat - mid_lat) <= 0.10 * H]
        tip_band = pts[lat >= tip_lat - 0.08 * H]

        # Mid-wing joint sits along the upper leading edge of the wing arch
        if len(mid_band) >= 5:
            mid_y = float(np.median(mid_band[:, 1]))
            mid_z = float(np.percentile(mid_band[:, 2], 70))
        else:
            mid_y = y_root + 0.06 * H
            mid_z = sh_z + 0.08 * H

        if len(tip_band) >= 3:
            tip_y = float(np.median(tip_band[:, 1]))
            tip_z = float(np.median(tip_band[:, 2]))
        else:
            tip_y = mid_y + 0.04 * H
            tip_z = mid_z - 0.05 * H

        root_pt = (x0 + sgn * 0.055 * H, y_root, z_root)
        mid_pt = (x0 + sgn * mid_lat, mid_y, mid_z)
        tip_pt = (x0 + sgn * tip_lat, tip_y, tip_z)
        bones[f"wing_{s}_01"] = (root_pt, mid_pt)
        bones[f"wing_{s}_02"] = (mid_pt, tip_pt)

    return bones


def animate_wings(arm, clips: dict[str, tuple[int, bool]]) -> None:
    """Layer seamless procedural wing-flapping keyframes onto every clip if wing bones exist."""
    import bpy

    from .common import log
    from .procedural import Poser

    if not all(b in arm.pose.bones for b in WING_BONES):
        return

    poser = Poser(arm)
    for clip_name, (n_frames, _loop) in clips.items():
        act = bpy.data.actions.get(clip_name)
        if act is None:
            continue
        arm.animation_data_create()
        arm.animation_data.action = act

        step = max(1, n_frames // 24)
        frames = sorted(set(range(0, n_frames + 1, step)) | {0, n_frames})

        for f in frames:
            t = f / max(1, n_frames)
            p = 2.0 * math.pi * t

            if clip_name == "Idle":
                # Slow, menacing breathing wing swell
                flap1 = 6.0 * math.sin(p)
                sweep1 = 7.0 * math.sin(p)
                flap2 = 9.0 * math.sin(p - 0.65)
                sweep2 = 8.0 * math.sin(p - 0.65)
            elif clip_name == "Walk":
                # Steady rhythmic wing beat
                flap1 = 12.0 * math.sin(p)
                sweep1 = 14.0 * math.sin(p)
                flap2 = 16.0 * math.sin(p - 0.75)
                sweep2 = 14.0 * math.sin(p - 0.75)
            elif clip_name == "Run":
                # Energetic wing-strokes
                flap1 = 18.0 * math.sin(p)
                sweep1 = -8.0 + 20.0 * math.sin(p)
                flap2 = 24.0 * math.sin(p - 0.8)
                sweep2 = 20.0 * math.sin(p - 0.8)
            elif clip_name == "Sprint":
                # Fast, powerful swept-back aerodynamic beats
                flap1 = 24.0 * math.sin(p)
                sweep1 = -14.0 + 24.0 * math.sin(p)
                flap2 = 30.0 * math.sin(p - 0.85)
                sweep2 = 24.0 * math.sin(p - 0.85)
            elif clip_name == "Attack":
                # Wind-up: flare wide & back -> Strike: snap aggressively forward -> Recover
                if t < 0.35:
                    k = math.sin((t / 0.35) * math.pi * 0.5)
                    flap1, sweep1 = 18.0 * k, -22.0 * k
                    flap2, sweep2 = 14.0 * k, -18.0 * k
                elif t < 0.65:
                    k = (t - 0.35) / 0.30
                    s = 1.0 - (1.0 - k) ** 2
                    flap1 = 18.0 - 30.0 * s
                    sweep1 = -22.0 + 48.0 * s
                    flap2 = 14.0 - 34.0 * s
                    sweep2 = -18.0 + 44.0 * s
                else:
                    k = (t - 0.65) / 0.35
                    s = 1.0 - (1.0 - k) ** 2
                    flap1 = -12.0 * (1.0 - s)
                    sweep1 = 26.0 * (1.0 - s)
                    flap2 = -20.0 * (1.0 - s)
                    sweep2 = 26.0 * (1.0 - s)
            else:
                flap1 = 10.0 * math.sin(p)
                sweep1 = 10.0 * math.sin(p)
                flap2 = 12.0 * math.sin(p - 0.7)
                sweep2 = 12.0 * math.sin(p - 0.7)

            for s, sgn in (("l", 1.0), ("r", -1.0)):
                # Armature space (character faces -Y):
                # Y = roll (flaps wing up/down), Z = yaw (sweeps wing forward/back)
                poser.rot(f"wing_{s}_01", f, x=0.0, y=sgn * flap1, z=-sgn * sweep1)
                poser.rot(f"wing_{s}_02", f, x=0.0, y=sgn * flap2, z=-sgn * sweep2)

    log(f"Animated wing joints ({', '.join(WING_BONES)}) across {len(clips)} clip(s)")
