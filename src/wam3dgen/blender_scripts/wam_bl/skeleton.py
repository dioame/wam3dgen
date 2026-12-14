"""Skeleton construction (Mesh2Motion bone names or wam3dgen's procedural layout) and skinning."""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Vector

from .cape import detect_cape_bones
from .common import log, mesh_vertices
from .wings import detect_wing_bones

M2M_ORDER = [  # parent before child; Mesh2Motion "human" names, fingers omitted
    "pelvis",
    "spine_01",
    "spine_02",
    "spine_03",
    "neck_01",
    "head",
    "clavicle_l",
    "upperarm_l",
    "lowerarm_l",
    "hand_l",
    "clavicle_r",
    "upperarm_r",
    "lowerarm_r",
    "hand_r",
    "thigh_l",
    "calf_l",
    "foot_l",
    "ball_l",
    "thigh_r",
    "calf_r",
    "foot_r",
    "ball_r",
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
    parents = {
        "pelvis": "root",
        "spine_01": "pelvis",
        "spine_02": "spine_01",
        "spine_03": "spine_02",
        "neck_01": "spine_03",
        "head": "neck_01",
    }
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
        parents.update(
            {
                f"clavicle_{s}": "spine_03",
                f"upperarm_{s}": f"clavicle_{s}",
                f"lowerarm_{s}": f"upperarm_{s}",
                f"hand_{s}": f"lowerarm_{s}",
                f"thigh_{s}": "pelvis",
                f"calf_{s}": f"thigh_{s}",
                f"foot_{s}": f"calf_{s}",
                f"ball_{s}": f"foot_{s}",
            }
        )
        connected |= {f"upperarm_{s}", f"lowerarm_{s}", f"hand_{s}", f"calf_{s}", f"foot_{s}", f"ball_{s}"}
    return Q, parents, connected


def build_armature(J, name, style="m2m", V=None, wings="auto", cape=False):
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
        "hips": "root",
        "spine": "hips",
        "chest": "spine",
        "neck": "chest",
        "head": "neck",
        "thigh.L": "hips",
        "shin.L": "thigh.L",
        "foot.L": "shin.L",
        "thigh.R": "hips",
        "shin.R": "thigh.R",
        "foot.R": "shin.R",
        "upper_arm.L": "chest",
        "forearm.L": "upper_arm.L",
        "hand.L": "forearm.L",
        "upper_arm.R": "chest",
        "forearm.R": "upper_arm.R",
        "hand.R": "forearm.R",
    }
    connected = {
        "spine",
        "chest",
        "neck",
        "head",
        "shin.L",
        "foot.L",
        "shin.R",
        "foot.R",
        "forearm.L",
        "hand.L",
        "forearm.R",
        "hand.R",
    }
    if style == "m2m":
        P, parents, connected = to_m2m_skeleton(P, H, x0)

    # Auto-detect (or force) wing joints for winged characters (e.g. Manananggal, winged bosses).
    if wings != "off" and V is not None:
        wing_bones = detect_wing_bones(V, J)
        if wing_bones is not None:
            wing_parent = "spine_03" if style == "m2m" else "chest"
            for bname, (h_pt, t_pt) in wing_bones.items():
                P[bname] = (Vector(h_pt), Vector(t_pt))
            for s in ("l", "r"):
                parents[f"wing_{s}_01"] = wing_parent
                parents[f"wing_{s}_02"] = f"wing_{s}_01"
                connected.add(f"wing_{s}_02")
            log(f"Added wing joints: {', '.join(wing_bones.keys())} (parent: {wing_parent})")

    # Opt-in cape chains down the back (cloth fused into the body mesh).
    if cape and V is not None:
        cape_bones = detect_cape_bones(V, J)
        if cape_bones is None:
            log("WARNING: --cape given but no cape detected (nothing hangs behind the legs)")
        else:
            cape_parent = "spine_03" if style == "m2m" else "chest"
            for bname, (h_pt, t_pt) in cape_bones.items():
                P[bname] = (Vector(h_pt), Vector(t_pt))
            for bname in cape_bones:
                _c, _s = bname.split("_")[1:]
                parents[bname] = cape_parent if _s == "1" else f"cape_{_c}_{int(_s) - 1}"
                if _s != "1":
                    connected.add(bname)
            log(f"Added cape joints: {len(cape_bones)} bones (parent: {cape_parent})")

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
    for b in deform:
        if b.name not in mesh.vertex_groups:
            mesh.vertex_groups.new(name=b.name)
    missing = [v.index for v in mesh.data.vertices if sum(g.weight for g in v.groups) < 1e-4]
    if missing:
        P = V[missing]
        ab = tails - heads
        t = np.clip(
            np.einsum("nbk,bk->nb", P[:, None, :] - heads[None], ab) / np.maximum((ab * ab).sum(1), 1e-9)[None], 0, 1
        )
        closest = heads[None] + t[..., None] * ab[None]
        nearest = np.argmin(np.linalg.norm(P[:, None, :] - closest, axis=2), axis=1)
        for vi, bi in zip(missing, nearest, strict=True):
            mesh.vertex_groups[deform[bi].name].add([vi], 1.0, "REPLACE")
    log(f"Skinned {len(V)} verts ({len(missing)} filled by nearest bone)")
