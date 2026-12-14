"""Pure limb-depth helpers (no bpy/mathutils; floats only, so host tests can import)."""

from __future__ import annotations


def snap_knee_depth(hip_y, hip_z, knee_y, knee_z, ankle_y, ankle_z, H):
    """Knee depth constrained to the hip-ankle line (character faces -Y).

    depth_at() averages every surface near the knee, so a cape or skirt behind the
    legs drags the pivot out of the leg. Real knees sit on, or a little in front of,
    the hip-ankle line: keep the measured offset only within [-0.03H, +0.01H].
    """
    t = (hip_z - knee_z) / max(hip_z - ankle_z, 1e-6)
    t = min(max(t, 0.0), 1.0)
    line = hip_y + t * (ankle_y - hip_y)
    return line + min(max(knee_y - line, -0.03 * H), 0.01 * H)
