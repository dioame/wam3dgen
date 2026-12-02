"""Stage 3 (runs INSIDE Blender): auto-rig a humanoid and give it real animation clips.

Invoked as:  blender -b --factory-startup --python rig_animate.py -- job.json

Job keys: blend, out_dir, name, formats, debug_dir

Works on the finished `<name>.blend` from blender_unity.py: one mesh named
<name>, metres, Z up, facing -Y (Unity +Z), feet on Z=0.

1. Estimate joints from the mesh shape (legs from the lower-leg slice, crotch
   from the gap between the legs, hands from the outermost arm points, neck
   from where the body narrows above the shoulders).
2. Build a 17-bone skeleton and skin the mesh (Blender bone-heat weights,
   with a nearest-bone fallback for anything heat weighting misses).
3. Idle, Walk and Attack clips: by default Mesh2Motion's CC0 human clips
   (third_party/mesh2motion) retargeted onto a skeleton with Mesh2Motion bone
   names; `anim: procedural` keyframes simple built-in clips instead.
4. Export a rigged FBX + GLB, plus debug renders (skeleton overlay and
   animation frames) and <name>_rig.json describing the clips.
"""

import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 24
CLIPS = {  # name: (frames, loop)
    "Idle": (48, True),
    "Walk": (16, True),
    "Attack": (14, False),
}


def log(msg):
    print(f"[wam3dgen:rig] {msg}", flush=True)


def load_job():
    argv = sys.argv
    with open(argv[argv.index("--") + 1], encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- joints

def mesh_vertices(obj):
    me = obj.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    mw = np.array(obj.matrix_world)
    return co @ mw[:3, :3].T + mw[:3, 3]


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
        m = ((V[:, 2] >= z) & (V[:, 2] < z + 0.012 * H)
             & (np.abs(V[:, 0] - x0) < 0.18 * d) & (np.abs(V[:, 1] - leg_y) < 0.025 * H))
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
    J.update(dict(x0=x0, leg_y=leg_y, xl=xl, xr=xr, hip_z=hip_z, neck=neck,
                  sh_z=sh_z, sh_half=sh_half, hands=hands))
    log(f"hip {hip_z / H:.2f}H, shoulders {sh_z / H:.2f}H (half-width {sh_half / H:.2f}H), "
        f"neck {neck / H:.2f}H, hands z {hands['L'].z / H:.2f}/{hands['R'].z / H:.2f}H")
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


# --------------------------------------------------------------------------- skeleton

def build_armature(J, name, style="m2m"):
    H, x0, y = J["H"], J["x0"], J["leg_y"]
    hip_z, neck, sh_z = J["hip_z"], J["neck"], J["sh_z"]
    P = {}
    P["root"] = (Vector((x0, y, 0)), Vector((x0, y, 0.12 * H)))
    pelvis = Vector((x0, y, hip_z))
    spine0 = Vector((x0, y, hip_z + 0.10 * (neck - hip_z)))
    chest0 = Vector((x0, y, hip_z + 0.50 * (neck - hip_z)))
    neck0 = Vector((x0, y, neck - 0.02 * H))
    head0 = Vector((x0, y, neck + 0.03 * H))
    P["hips"] = (pelvis, spine0)
    P["spine"] = (spine0, chest0)
    P["chest"] = (chest0, neck0)
    P["neck"] = (neck0, head0)
    P["head"] = (head0, Vector((x0, y, J["H"] * 0.995)))
    kp = J.get("kp", {})
    for side, lx in (("L", J["xl"]), ("R", J["xr"])):
        hx = x0 + (lx - x0) * 0.9
        hipj = kp.get(f"hip.{side}", Vector((hx, y, hip_z - 0.02 * H)))
        ankle = kp.get(f"ankle.{side}", Vector((lx, y + 0.005 * H, 0.05 * H)))
        ankle = Vector((ankle.x, ankle.y, max(ankle.z, 0.035 * H)))
        knee = kp.get(f"knee.{side}", (hipj + ankle) / 2 + Vector((0, -0.015 * H, 0)))
        toe = Vector((ankle.x, ankle.y - 0.09 * H, 0.012 * H))
        P[f"thigh.{side}"] = (hipj, knee)
        P[f"shin.{side}"] = (knee, ankle)
        P[f"foot.{side}"] = (ankle, toe)
        sgn = 1 if side == "L" else -1
        shoulder = kp.get(f"shoulder.{side}", Vector((x0 + sgn * J["sh_half"], y, sh_z)))
        hand = J["hands"][side]
        wrist = kp.get(f"wrist.{side}", hand + (shoulder - hand).normalized() * 0.035 * H)
        elbow = kp.get(f"elbow.{side}", (shoulder + wrist) / 2 + Vector((0, 0.02 * H, 0)))
        P[f"upper_arm.{side}"] = (shoulder, elbow)
        P[f"forearm.{side}"] = (elbow, wrist)
        P[f"hand.{side}"] = (wrist, wrist + (wrist - elbow).normalized() * 0.06 * H)
    parents = {
        "hips": "root", "spine": "hips", "chest": "spine", "neck": "chest", "head": "neck",
        "thigh.L": "hips", "shin.L": "thigh.L", "foot.L": "shin.L",
        "thigh.R": "hips", "shin.R": "thigh.R", "foot.R": "shin.R",
        "upper_arm.L": "chest", "forearm.L": "upper_arm.L", "hand.L": "forearm.L",
        "upper_arm.R": "chest", "forearm.R": "upper_arm.R", "hand.R": "forearm.R",
    }
    connected = {"spine", "chest", "neck", "head", "shin.L", "foot.L", "shin.R", "foot.R",
                 "forearm.L", "hand.L", "forearm.R", "hand.R"}
    if style == "m2m":
        P, parents, connected = to_m2m_skeleton(P, H, x0)

    arm_data = bpy.data.armatures.new(f"{name}_Armature")
    arm = bpy.data.objects.new("Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones
    for bname, (h, t) in P.items():
        b = eb.new(bname)
        b.head, b.tail = h, t
    for bname, par in parents.items():
        eb[bname].parent = eb[par]
        eb[bname].use_connect = bname in connected
    bpy.ops.armature.select_all(action="SELECT")
    bpy.ops.armature.calculate_roll(type="GLOBAL_POS_Y")
    bpy.ops.object.mode_set(mode="OBJECT")
    arm_data.bones["root"].use_deform = False
    return arm, P


M2M_ORDER = [  # parent before child; Mesh2Motion "human" names, fingers omitted
    "pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head",
    "clavicle_l", "upperarm_l", "lowerarm_l", "hand_l",
    "clavicle_r", "upperarm_r", "lowerarm_r", "hand_r",
    "thigh_l", "calf_l", "foot_l", "ball_l", "thigh_r", "calf_r", "foot_r", "ball_r",
]


DIRECTION_MATCHED = {"clavicle", "upperarm", "lowerarm", "hand"}


def to_m2m_skeleton(P, H, x0):
    """Rename/split our joint layout into Mesh2Motion's human skeleton (minus fingers)."""
    Q = {"root": P["root"], "pelvis": P["hips"]}
    s0, c0 = P["spine"]
    mid = (s0 + c0) / 2
    Q["spine_01"], Q["spine_02"], Q["spine_03"] = (s0, mid), (mid, c0), P["chest"]
    Q["neck_01"], Q["head"] = P["neck"], P["head"]
    chest_top = P["chest"][1]
    parents = {"pelvis": "root", "spine_01": "pelvis", "spine_02": "spine_01", "spine_03": "spine_02",
               "neck_01": "spine_03", "head": "neck_01"}
    connected = {"spine_01", "spine_02", "spine_03", "neck_01", "head"}
    for side, s in (("L", "l"), ("R", "r")):
        sgn = 1 if side == "L" else -1
        shoulder, elbow = P[f"upper_arm.{side}"]
        clav = Vector((x0 + sgn * 0.012 * H, shoulder.y, chest_top.z - 0.015 * H))
        Q[f"clavicle_{s}"] = (clav, shoulder)
        Q[f"upperarm_{s}"] = P[f"upper_arm.{side}"]
        Q[f"lowerarm_{s}"] = P[f"forearm.{side}"]
        Q[f"hand_{s}"] = P[f"hand.{side}"]
        Q[f"thigh_{s}"] = P[f"thigh.{side}"]
        Q[f"calf_{s}"] = P[f"shin.{side}"]
        ankle, toe = P[f"foot.{side}"]
        ball = Vector((ankle.x, ankle.y + (toe.y - ankle.y) * 0.6, 0.015 * H))
        Q[f"foot_{s}"] = (ankle, ball)
        Q[f"ball_{s}"] = (ball, toe)
        parents.update({f"clavicle_{s}": "spine_03", f"upperarm_{s}": f"clavicle_{s}",
                        f"lowerarm_{s}": f"upperarm_{s}", f"hand_{s}": f"lowerarm_{s}",
                        f"thigh_{s}": "pelvis", f"calf_{s}": f"thigh_{s}",
                        f"foot_{s}": f"calf_{s}", f"ball_{s}": f"foot_{s}"})
        connected |= {f"upperarm_{s}", f"lowerarm_{s}", f"hand_{s}", f"calf_{s}", f"foot_{s}", f"ball_{s}"}
    return Q, parents, connected


def import_clip(path):
    """Import a Mesh2Motion animation GLB; returns (source armature, its action)."""
    before_obj, before_act = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before_obj]
    src = next(o for o in new if o.type == "ARMATURE")
    for o in new:
        if o is not src:
            bpy.data.objects.remove(o, do_unlink=True)
    act = (src.animation_data.action if src.animation_data and src.animation_data.action
           else next(a for a in bpy.data.actions if a not in before_act))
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
        baked.append({b: (tgt.pose.bones[b].rotation_quaternion.copy(),
                          tgt.pose.bones[b].location.copy()) for b in bones})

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


def walk_speed_per_height(arm, H, clip="Walk"):
    """Ground speed (body heights / s) at which a locomotion clip's planted feet don't slide.

    Uses the speed measured on Mesh2Motion's own skeleton, scaled by leg length
    (stored by build_m2m_clips), when available; otherwise measures this rig.
    """
    if clip in M2M_SPEEDS:
        return M2M_SPEEDS[clip] / H
    return foot_speed(arm, bpy.data.actions[clip], H) / H


M2M_SPEEDS = {}  # clip name -> m/s for the current character (leg-length scaled)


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


def build_m2m_clips(arm, H, m2m_dir, run_clip="jog"):
    """Idle / Walk / Run / Attack from Mesh2Motion (CC0) retargeted onto our skeleton."""
    clips = {}
    wanted = [("Idle", "idle-a", True), ("Walk", "walk", True), ("Run", run_clip, True),
              ("Sprint", "sprint", True), ("Attack", "sword-attack", False)]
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


def skin(mesh, arm):
    bpy.ops.object.select_all(action="DESELECT")
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")

    # Nearest-bone fallback for vertices bone-heat left unweighted.
    deform = [b for b in arm.data.bones if b.use_deform]
    heads = np.array([list(arm.matrix_world @ b.head_local) for b in deform])
    tails = np.array([list(arm.matrix_world @ b.tail_local) for b in deform])
    V = mesh_vertices(mesh)
    groups = {vg.index: vg for vg in mesh.vertex_groups}
    for b in deform:
        if b.name not in mesh.vertex_groups:
            mesh.vertex_groups.new(name=b.name)
    missing = [v.index for v in mesh.data.vertices if sum(g.weight for g in v.groups) < 1e-4]
    if missing:
        P = V[missing]
        ab = tails - heads
        t = np.clip(np.einsum("nbk,bk->nb", P[:, None, :] - heads[None], ab)
                    / np.maximum((ab * ab).sum(1), 1e-9)[None], 0, 1)
        closest = heads[None] + t[..., None] * ab[None]
        nearest = np.argmin(np.linalg.norm(P[:, None, :] - closest, axis=2), axis=1)
        for vi, bi in zip(missing, nearest):
            mesh.vertex_groups[deform[bi].name].add([vi], 1.0, "REPLACE")
    log(f"Skinned {len(V)} verts ({len(missing)} filled by nearest bone)")


# --------------------------------------------------------------------------- animation

class Poser:
    """Key bone rotations given as armature-space Euler angles (degrees).

    Axes (character faces -Y): X = pitch (negative swings a limb forward),
    Y = roll, Z = yaw (positive turns the character to its left).
    """

    def __init__(self, arm):
        self.arm = arm
        self.rest = {pb.name: pb.bone.matrix_local.to_3x3() for pb in arm.pose.bones}
        for pb in arm.pose.bones:
            pb.rotation_mode = "QUATERNION"

    def clear(self):
        for pb in self.arm.pose.bones:
            pb.rotation_quaternion = Quaternion()
            pb.location = Vector()

    def rot(self, bone, frame, x=0.0, y=0.0, z=0.0):
        M = self.rest[bone]
        R = Euler((math.radians(x), math.radians(y), math.radians(z)), "XYZ").to_matrix()
        q = (M.inverted() @ R @ M).to_quaternion()
        pb = self.arm.pose.bones[bone]
        pb.rotation_quaternion = q
        pb.keyframe_insert("rotation_quaternion", frame=frame)

    def move(self, bone, frame, dx=0.0, dy=0.0, dz=0.0):
        M = self.rest[bone]
        pb = self.arm.pose.bones[bone]
        pb.location = M.inverted() @ Vector((dx, dy, dz))
        pb.keyframe_insert("location", frame=frame)


def new_action(arm, name):
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    return act


def key_all_rest(poser, frame):
    for pb in poser.arm.pose.bones:
        poser.rot(pb.name, frame)
        poser.move(pb.name, frame)


def make_idle(poser, H):
    n, _ = CLIPS["Idle"]
    for f in range(0, n + 1, 4):
        p = 2 * math.pi * f / n
        b = math.sin(p)
        poser.move("hips", f, dz=-0.004 * H * (1 - math.cos(p)) / 2)
        poser.rot("spine", f, x=-1.5 * b)
        poser.rot("chest", f, x=-2.0 * b)
        poser.rot("neck", f, x=1.0 * b)
        poser.rot("head", f, x=1.5 * b, z=2.0 * math.sin(p / 2))
        for s, sg in (("L", 1), ("R", -1)):
            poser.rot(f"upper_arm.{s}", f, x=-2.0 * b, y=sg * 2.0 * b)
            poser.rot(f"forearm.{s}", f, x=-6.0 - 2.0 * b)
            poser.rot(f"thigh.{s}", f)
            poser.rot(f"shin.{s}", f)
            poser.rot(f"foot.{s}", f)


def make_walk(poser, H):
    """A brisk walk/jog cycle: legs, knees, feet, counter-swinging arms, hip bob."""
    n, _ = CLIPS["Walk"]
    for f in range(0, n + 1, 1):
        p = 2 * math.pi * f / n
        s = math.sin(p)
        # Two bobs per cycle: lowest at foot contact.
        poser.move("hips", f, dz=0.018 * H * (math.cos(2 * p) - 1) / 2 + 0.012 * H)
        poser.rot("hips", f, z=6.0 * s, y=3.0 * math.cos(p))
        poser.rot("spine", f, x=-6.0, z=-3.0 * s)
        poser.rot("chest", f, x=-3.0, z=-5.0 * s)
        poser.rot("neck", f, z=2.0 * s)
        poser.rot("head", f, x=3.0, z=2.0 * s)
        for side, ph in (("L", 0.0), ("R", math.pi)):
            q = p + ph
            thigh = -34.0 * math.sin(q)                      # forward swing is negative
            knee = 8.0 + 52.0 * max(0.0, math.sin(q + 1.35)) ** 1.5  # bend while swinging through
            foot = -0.55 * (thigh + knee) + 8.0 * max(0.0, -math.sin(q))  # toe-off push
            poser.rot(f"thigh.{side}", f, x=thigh)
            poser.rot(f"shin.{side}", f, x=knee)
            poser.rot(f"foot.{side}", f, x=foot)
            arm_sw = 30.0 * math.sin(q)                      # opposite to the same-side leg
            poser.rot(f"upper_arm.{side}", f, x=-arm_sw)
            poser.rot(f"forearm.{side}", f, x=-22.0 - 18.0 * max(0.0, math.sin(q)))
            poser.rot(f"hand.{side}", f)


def make_attack(poser, H):
    """Overhead right-hand strike with a forward step: windup -> strike -> recover."""
    keys = [  # frame, pose dict
        (0, {}),
        (4, {"spine": (6, 0, 18), "chest": (8, 0, 22), "head": (-4, 0, -14),
             "upper_arm.R": (-150, 0, -10), "forearm.R": (-55, 0, 0),
             "upper_arm.L": (-25, 0, 10), "forearm.L": (-40, 0, 0),
             "thigh.L": (-10, 0, 0), "shin.L": (14, 0, 0), "thigh.R": (8, 0, 0), "shin.R": (10, 0, 0),
             "_hips": -0.025}),
        (7, {"spine": (-16, 0, -14), "chest": (-14, 0, -20), "head": (8, 0, 10),
             "upper_arm.R": (-35, 0, 15), "forearm.R": (-8, 0, 0),
             "upper_arm.L": (20, 0, 0), "forearm.L": (-30, 0, 0),
             "thigh.L": (-32, 0, 0), "shin.L": (28, 0, 0), "foot.L": (4, 0, 0),
             "thigh.R": (16, 0, 0), "shin.R": (8, 0, 0), "_hips": -0.045}),
        (9, {"spine": (-14, 0, -10), "chest": (-10, 0, -14), "head": (6, 0, 6),
             "upper_arm.R": (-25, 0, 12), "forearm.R": (-12, 0, 0),
             "upper_arm.L": (14, 0, 0), "forearm.L": (-28, 0, 0),
             "thigh.L": (-28, 0, 0), "shin.L": (26, 0, 0),
             "thigh.R": (14, 0, 0), "shin.R": (8, 0, 0), "_hips": -0.04}),
        (CLIPS["Attack"][0], {}),
    ]
    bones = [pb.name for pb in poser.arm.pose.bones if pb.name != "root"]
    for f, pose in keys:
        for b in bones:
            x, y, z = pose.get(b, (0, 0, 0))
            if b in ("forearm.L", "forearm.R") and b not in pose:
                x = -6.0  # relaxed elbows at rest
            poser.rot(b, f, x, y, z)
        poser.move("hips", f, dz=pose.get("_hips", 0.0) * H)


def build_clips(arm, H):
    poser = Poser(arm)
    for name, fn in (("Idle", make_idle), ("Walk", make_walk), ("Attack", make_attack)):
        poser.clear()
        act = new_action(arm, name)
        n, loop = CLIPS[name]
        fn(poser, H)
        act.frame_range = (0, n)
        if hasattr(act, "use_frame_range"):
            act.use_frame_range = True
        if hasattr(act, "use_cyclic"):
            act.use_cyclic = loop
        log(f"Clip {name}: {n} frames ({n / FPS:.2f}s){' loop' if loop else ''}")
    poser.clear()
    arm.animation_data.action = bpy.data.actions["Idle"]
    return dict(CLIPS)


# --------------------------------------------------------------------------- export / debug

def export(arm, mesh, out_dir, name, formats):
    paths = {}
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = arm
    if "fbx" in formats:
        p = os.path.join(out_dir, f"{name}.fbx")
        # Static meshes bake the axis conversion in Blender (bake_space_transform);
        # that's unsupported with armatures, and Unity's "Bake Axis Conversion" then
        # leaves the character facing -Z. Turning the armature object (not its bones,
        # weights or keys) 180 degrees for the FBX only restores "faces Unity +Z".
        # Don't change axis_forward instead: that breaks the animation in Unity.
        fbx_turn = float(os.environ.get("WAM3DGEN_FBX_TURN_DEG", "180"))  # test hook
        arm.rotation_euler = (0.0, 0.0, math.radians(fbx_turn))
        bpy.context.view_layer.update()
        bpy.ops.export_scene.fbx(
            filepath=p, use_selection=True, object_types={"ARMATURE", "MESH"},
            apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
            axis_forward=os.environ.get("WAM3DGEN_FBX_FORWARD", "-Z"), axis_up="Y",
            bake_space_transform=False,
            mesh_smooth_type="FACE", add_leaf_bones=False, primary_bone_axis="Y",
            secondary_bone_axis="X", armature_nodetype="NULL",
            bake_anim=True, bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False,
            bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0,
            path_mode="STRIP",
        )
        arm.rotation_euler = (0.0, 0.0, 0.0)  # GLB / .blend keep the normal orientation
        bpy.context.view_layer.update()
        paths["fbx"] = p
    if "glb" in formats:
        p = os.path.join(out_dir, f"{name}.glb")
        bpy.ops.export_scene.gltf(filepath=p, use_selection=True, export_format="GLB",
                                  export_yup=True, export_animations=True,
                                  export_animation_mode="ACTIONS")
        paths["glb"] = p
    blend = os.path.join(out_dir, f"{name}.blend")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
    paths["blend"] = blend
    return paths


def setup_render(res=384):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.display.shading.show_specular_highlight = False
    scene.render.resolution_x = scene.render.resolution_y = res
    if scene.world is None:
        scene.world = bpy.data.worlds.new("W")
    cam = bpy.data.objects.get("RigCam")
    if cam is None:
        cam = bpy.data.objects.new("RigCam", bpy.data.cameras.new("RigCam"))
        scene.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    scene.camera = cam
    return scene, cam


def aim(cam, H, az_deg, scale=1.25, elev=0.12):
    a = math.radians(az_deg)
    target = Vector((0, 0, H / 2))
    cam.location = target + Vector((math.sin(a), -math.cos(a), elev)) * (H * 3)
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = H * scale


def debug_renders(arm, mesh, P, H, debug_dir, name):
    os.makedirs(debug_dir, exist_ok=True)
    scene, cam = setup_render()
    shots = []
    # 1. Skeleton overlay: joint spheres over a see-through mesh, front + side.
    mat = bpy.data.materials.new("JointMat")
    mat.diffuse_color = (1.0, 0.25, 0.1, 1.0)
    balls = []
    for bname, (h, t) in P.items():
        for pnt in (h, t):
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.012 * H, location=pnt, segments=8, ring_count=6)
            o = bpy.context.active_object
            o.data.materials.append(mat)
            balls.append(o)
    scene.display.shading.show_xray = True
    scene.display.shading.xray_alpha = 0.35
    scene.display.shading.color_type = "MATERIAL"
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.rotation_quaternion = Quaternion()
        pb.location = Vector()
    for label, az in (("skeleton_front", 0), ("skeleton_side", 90)):
        aim(cam, H, az)
        scene.render.filepath = os.path.join(debug_dir, f"{name}_{label}.png")
        bpy.ops.render.render(write_still=True)
        shots.append(scene.render.filepath)
    for o in balls:
        bpy.data.objects.remove(o, do_unlink=True)
    scene.display.shading.show_xray = False
    scene.display.shading.color_type = "TEXTURE"

    # 2. Animation frames.
    for clip, fracs, az in (("Run", (0, .25, .5, .75), 90), ("Sprint", (0, .25, .5, .75), 90),
                            ("Walk", (0, .25, .5, .75), 90),
                            ("Walk", (0, .25, .5, .75), 30), ("Attack", (0, .3, .5, .7), 60),
                            ("Idle", (0, .5), 30)):
        act = bpy.data.actions.get(clip)
        if act is None:
            continue
        arm.animation_data.action = act
        aim(cam, H, az)
        n = int(act.frame_range[1])
        for f in sorted({int(round(fr * n)) for fr in fracs}):
            scene.frame_set(f)
            scene.render.filepath = os.path.join(debug_dir, f"{name}_{clip.lower()}_az{az}_f{f:02d}.png")
            bpy.ops.render.render(write_still=True)
            shots.append(scene.render.filepath)
    arm.animation_data.action = bpy.data.actions["Idle"]
    scene.frame_set(0)
    return shots


FRONT_RES = 1024
FRONT_SCALE = 1.15


def render_front(mesh, path):
    """Level orthographic front render: pixel (px, py) -> world (x, z) exactly."""
    V = mesh_vertices(mesh)
    H = float(V[:, 2].max())
    scene, cam = setup_render(FRONT_RES)
    scene.render.film_transparent = False
    aim(cam, H, 0, scale=FRONT_SCALE, elev=0.0)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return {"H": H, "ortho_scale": H * FRONT_SCALE, "res": FRONT_RES,
            "cx": float(cam.location.x), "cz": H / 2}


def pixels_to_world(kp_px, cam):
    out = {}
    s, res = cam["ortho_scale"], cam["res"]
    for n, (px, py, vis) in kp_px.items():
        out[n] = (cam["cx"] + (px / res - 0.5) * s, cam["cz"] + (0.5 - py / res) * s, vis)
    return out


def main():
    job = load_job()
    bpy.ops.wm.open_mainfile(filepath=job["blend"])
    name = job["name"]
    if job.get("mode") == "export_fbx":
        # Re-export an already-rigged .blend (used by tests and for quick fixes).
        arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
        mesh = bpy.data.objects.get(name) or next(o for o in bpy.data.objects if o.type == "MESH")
        export(arm, mesh, job["out_dir"], name, ["fbx"])
        log(f"Re-exported FBX to {job['out_dir']}")
        return
    if job.get("mode") == "render_front":
        mesh = bpy.data.objects.get(name) or next(o for o in bpy.data.objects if o.type == "MESH")
        arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
        if arm is not None and arm.animation_data:
            arm.animation_data.action = None  # rest pose
            for pb in arm.pose.bones:
                pb.matrix_basis = Matrix()
        info = render_front(mesh, job["front_png"])
        with open(job["front_json"], "w", encoding="utf-8") as f:
            json.dump(info, f, indent=2)
        log("Front render for pose detection written")
        return
    for o in [o for o in bpy.data.objects if o.type == "ARMATURE"]:
        bpy.data.objects.remove(o, do_unlink=True)  # re-rig cleanly
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    mesh = bpy.data.objects.get(name) or next(o for o in bpy.data.objects if o.type == "MESH")
    for m in list(mesh.modifiers):
        if m.type == "ARMATURE":
            mesh.modifiers.remove(m)
    mesh.vertex_groups.clear()
    mesh.parent = None

    scene = bpy.context.scene
    scene.render.fps = FPS
    V = mesh_vertices(mesh)
    J = estimate_joints(V)
    kpw = None
    if job.get("keypoints") and job.get("front_json"):
        with open(job["keypoints"], encoding="utf-8") as f:
            kp_px = json.load(f).get("joints", {})
        with open(job["front_json"], encoding="utf-8") as f:
            cam = json.load(f)
        if kp_px:
            kpw = pixels_to_world(kp_px, cam)
            apply_keypoints(J, V, kpw)
        else:
            log("pose: no body detected, using shape estimates")

    # Pivot on the pelvis, not the bounding-box centre: a bag, tail or cape shifts
    # the box, and in-game turning would then swing the body around an off-body point.
    H = J["H"]
    px = J["x0"]
    py = J["leg_y"]  # ankle depth: not skewed by bags/capes/tails like the hip region
    if abs(px) > 0.005 * H or abs(py) > 0.005 * H:
        mesh.data.transform(Matrix.Translation((-px, -py, 0.0)))
        mesh.data.update()
        V = mesh_vertices(mesh)
        J = estimate_joints(V)
        if kpw:
            apply_keypoints(J, V, {n: (x - px, z, vis) for n, (x, z, vis) in kpw.items()})
        log(f"Pivot moved to pelvis (shift x {-px:+.3f} m, y {-py:+.3f} m)")
    anim = job.get("anim", "mesh2motion")
    m2m_dir = job.get("m2m_dir")
    if anim == "mesh2motion" and not (m2m_dir and os.path.isfile(os.path.join(m2m_dir, "walk.glb"))):
        log("Mesh2Motion clips not found, falling back to procedural animation")
        anim = "procedural"
    arm, P = build_armature(J, name, style="m2m" if anim == "mesh2motion" else "wam")
    skin(mesh, arm)
    clips = (build_m2m_clips(arm, J["H"], m2m_dir, job.get("run_clip", "jog")) if anim == "mesh2motion"
             else build_clips(arm, J["H"]))
    wsph = walk_speed_per_height(arm, J["H"], "Walk")
    log(f"Walk natural speed {wsph * J['H']:.2f} m/s ({wsph:.2f} heights/s)")
    speeds = {}
    for gait in ("Run", "Sprint"):
        if gait in bpy.data.actions:
            speeds[gait] = walk_speed_per_height(arm, J["H"], gait)
            log(f"{gait} natural speed {speeds[gait] * J['H']:.2f} m/s ({speeds[gait]:.2f} heights/s)")
    arm.animation_data.action = bpy.data.actions["Idle"]
    shots = debug_renders(arm, mesh, P, J["H"], job["debug_dir"], name)
    paths = export(arm, mesh, job["out_dir"], name, job.get("formats", ["fbx", "glb"]))

    info = {
        "rig": "wam3dgen-m2m-human-v1" if anim == "mesh2motion" else "wam3dgen-humanoid-v1",
        "anim_source": anim,
        "fps": FPS,
        "height": J["H"],
        "walk_speed_per_height": wsph,
        "run_speed_per_height": speeds.get("Run", 0.0),
        "sprint_speed_per_height": speeds.get("Sprint", 0.0),
        "clips": [{"name": n, "frames": f, "seconds": f / FPS, "loop": lp} for n, (f, lp) in clips.items()],
        "bones": [b.name for b in arm.data.bones],
        "files": paths,
        "debug": shots,
    }
    with open(os.path.join(job["out_dir"], f"{name}_rig.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    log("Done: " + ", ".join(f"{k}={v}" for k, v in paths.items()))


main()
