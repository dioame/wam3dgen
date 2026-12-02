"""Mesh2Motion (CC0) clips: import, frame-by-frame retarget onto our skeleton, and no-slide
gait speeds measured on the source skeleton (planted toe) scaled by leg length."""

from __future__ import annotations

import os

import bpy
from mathutils import Matrix, Vector

from .common import FPS, log, new_action
from .skeleton import DIRECTION_MATCHED, M2M_ORDER

M2M_SPEEDS = {}  # clip name -> m/s for the current character (leg-length scaled)


def import_clip(path):
    """Import a Mesh2Motion animation GLB; returns (source armature, its action)."""
    before_obj, before_act = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before_obj]
    src = next(o for o in new if o.type == "ARMATURE")
    for o in new:
        if o is not src:
            bpy.data.objects.remove(o, do_unlink=True)
    act = (
        src.animation_data.action
        if src.animation_data and src.animation_data.action
        else next(a for a in bpy.data.actions if a not in before_act)
    )
    return src, act


def retarget_clip(src, src_act, tgt, clip_name, H_t, loop):
    """Copy a Mesh2Motion clip onto our skeleton, bone by bone.

    Our bones point along OUR limbs (A-pose); Mesh2Motion's rest is a T-pose.
    Arms, per frame: T_t = S_t . S_rest^-1 . A^-1 . T_rest, where A is the swing from
    the source rest direction to the target rest direction, so our arm points exactly
    where the source arm points (T- vs A-pose cancels). Spine/neck/head/legs get the
    source's rotation away from rest (T_t = S_t . S_rest^-1 . T_rest), keeping each
    character's own posture. Pelvis translation is scaled by height and forward
    drift is removed (in-place clip).
    """
    scene = bpy.context.scene
    bones = [b for b in M2M_ORDER if b in tgt.data.bones and b in src.data.bones]
    H_s = max(b.tail_local.z for b in src.data.bones)
    scale = H_t / H_s
    Srest = {b: src.data.bones[b].matrix_local.to_3x3() for b in bones}
    Trest = {b: tgt.data.bones[b].matrix_local.to_3x3() for b in bones}
    K = {}
    for b in bones:
        if b.split("_")[0] in DIRECTION_MATCHED:
            # Arms: rest poses really differ (Mesh2Motion T-pose vs our A-pose), so
            # make our bone point where the source bone points.
            dS, dT = Vector(Srest[b].col[1]).normalized(), Vector(Trest[b].col[1]).normalized()
            A = dS.rotation_difference(dT).to_matrix()
            K[b] = Srest[b].inverted() @ A.inverted() @ Trest[b]
        else:
            # Spine, neck, head, legs: both rests are "neutral upright", but the source
            # spine has an anatomical S-curve our straight bones lack. Transfer the
            # rotation AWAY from rest instead, so each character keeps its own
            # posture and stance: T_t = S_t . S_rest^-1 . T_rest.
            K[b] = Srest[b].inverted() @ Trest[b]

    src.animation_data.action = src_act
    f0, f1 = int(round(src_act.frame_range[0])), int(round(src_act.frame_range[1]))
    frames = list(range(f0, f1 + 1))
    pel_rest = src.data.bones["pelvis"].head_local.copy()
    offs = []
    for f in frames:
        scene.frame_set(f)
        offs.append((src.pose.bones["pelvis"].head - pel_rest) * scale)
    # Remove root motion drift in the ground plane (keep the vertical bob).
    n = len(offs)
    if n > 1:
        for axis in (0, 1):
            a0, a1 = offs[0][axis], offs[-1][axis]
            for i in range(n):
                offs[i][axis] -= a0 + (a1 - a0) * i / (n - 1)

    if tgt.animation_data:
        tgt.animation_data.action = None
    for pb in tgt.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.matrix_basis = Matrix()
    bpy.context.view_layer.update()
    tgt_pel_rest = tgt.data.bones["pelvis"].head_local.copy()
    baked = []  # per frame: {bone: (quat, loc)}
    for i, f in enumerate(frames):
        scene.frame_set(f)
        S = {b: src.pose.bones[b].matrix.to_3x3().normalized() for b in bones}
        for b in bones:
            pb = tgt.pose.bones[b]
            R = (S[b] @ K[b]).to_quaternion()
            head = (tgt_pel_rest + offs[i]) if b == "pelvis" else pb.head.copy()
            pb.matrix = Matrix.LocRotScale(head, R, Vector((1, 1, 1)))
            bpy.context.view_layer.update()
        baked.append(
            {b: (tgt.pose.bones[b].rotation_quaternion.copy(), tgt.pose.bones[b].location.copy()) for b in bones}
        )

    act = new_action(tgt, clip_name)
    for i, frame in enumerate(baked):
        for b, (q, loc) in frame.items():
            pb = tgt.pose.bones[b]
            pb.rotation_quaternion = q
            pb.keyframe_insert("rotation_quaternion", frame=i)
            if b == "pelvis":
                pb.location = loc
                pb.keyframe_insert("location", frame=i)
    act.frame_range = (0, len(frames) - 1)
    if hasattr(act, "use_frame_range"):
        act.use_frame_range = True
    if hasattr(act, "use_cyclic"):
        act.use_cyclic = loop
    return act, len(frames) - 1


def foot_speed(arm, act, H):
    """m/s at which a clip's planted feet don't slide on this armature.

    While a foot is on the ground (bottom of its arc) it moves backwards relative
    to the hips at exactly the travel speed.
    """
    scene = bpy.context.scene
    clip = act.name
    arm.animation_data.action = act
    f1 = int(act.frame_range[1])
    pel = "pelvis" if "pelvis" in arm.pose.bones else "hips"
    speeds = []
    # The toe joint ("ball") is what stays planted; the ankle lifts early in fast runs.
    if "ball_l" in arm.pose.bones:
        feet = ("ball_l", "ball_r")
    elif "foot_l" in arm.pose.bones:
        feet = ("foot_l", "foot_r")
    else:
        feet = ("foot.L", "foot.R")
    for foot in feet:
        ys, zs = [], []
        for f in range(0, f1 + 1):
            scene.frame_set(f)
            ys.append(arm.pose.bones[foot].head.y - arm.pose.bones[pel].head.y)
            zs.append(arm.pose.bones[foot].head.z)
        zmin, zmax = min(zs), max(zs)
        # "On the ground" = bottom of this foot's own arc: an absolute floor for walks,
        # widened to the lowest 15% of the arc for bouncier runs and odd proportions.
        walkish = clip == "Walk" or clip.endswith("_walk")
        tol = max(0.01 * H if walkish else 0.02 * H, 0.15 * (zmax - zmin))
        low = [z < zmin + tol for z in zs]
        # Each continuous ground contact: backward travel / contact time. Averaging over
        # the whole contact is robust for sprints whose feet touch down for 1-2 frames.
        i = 0
        while i < len(low):
            if not low[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(low) and low[j + 1]:
                j += 1
            if j > i and ys[j] > ys[i]:  # on the ground the foot moves backwards (+Y)
                speeds.append((ys[j] - ys[i]) * FPS / (j - i))
            i = j + 1
    if not speeds:
        return 1.58 * H
    speeds.sort()
    return speeds[len(speeds) // 2]


def walk_speed_per_height(arm, H, clip="Walk"):
    """Ground speed (body heights / s) at which a locomotion clip's planted feet don't slide.

    Uses the speed measured on Mesh2Motion's own skeleton, scaled by leg length
    (stored by build_m2m_clips), when available; otherwise measures this rig.
    """
    if clip in M2M_SPEEDS:
        return M2M_SPEEDS[clip] / H
    return foot_speed(arm, bpy.data.actions[clip], H) / H


def build_m2m_clips(arm, H, m2m_dir, run_clip="jog"):
    """Idle / Walk / Run / Attack from Mesh2Motion (CC0) retargeted onto our skeleton."""
    clips = {}
    wanted = [
        ("Idle", "idle-a", True),
        ("Walk", "walk", True),
        ("Run", run_clip, True),
        ("Sprint", "sprint", True),
        ("Attack", "sword-attack", False),
    ]
    for name, fname, loop in wanted:
        if not os.path.isfile(os.path.join(m2m_dir, f"{fname}.glb")):
            log(f"Clip {name}: {fname}.glb not in {m2m_dir}, skipped")
            continue
        src, src_act = import_clip(os.path.join(m2m_dir, f"{fname}.glb"))
        src_act.name = f"_m2m_src_{fname}"  # free the clip name for our action
        if name in ("Walk", "Run", "Sprint"):
            # Mesh2Motion's own skeleton has clean foot contacts; stride (and so speed at
            # the same cadence) scales with leg length. Robust for chibi and hunched bodies.
            H_s = max(b.tail_local.z for b in src.data.bones)
            v_src = foot_speed(src, src_act, H_s)
            leg_s = src.data.bones["thigh_l"].head_local.z
            leg_t = arm.data.bones["thigh_l"].head_local.z
            M2M_SPEEDS[name] = v_src * leg_t / leg_s
        act, n = retarget_clip(src, src_act, arm, name, H, loop)
        src_data = src.data
        bpy.data.objects.remove(src, do_unlink=True)
        bpy.data.armatures.remove(src_data)
        bpy.data.actions.remove(src_act)
        act.name = name
        clips[name] = (n, loop)
        log(f"Clip {name}: Mesh2Motion '{fname}' retargeted, {n} frames ({n / FPS:.2f}s){' loop' if loop else ''}")
    for m in list(bpy.data.meshes):  # imported preview meshes
        if m.users == 0:
            bpy.data.meshes.remove(m)
    arm.animation_data.action = bpy.data.actions["Idle"]
    return clips
