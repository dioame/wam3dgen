"""Cape bone auto-detection, weight transfer and procedural cape sway.

TripoSR fuses a cape/cloak into the body mesh, and auto-skinning glues it to the
nearest leg or arm. With ``--cape`` we add ``cape_{c}_{s}`` bone chains down the
back (the mesh faces -Y, so the back is +Y), bleed skin weights onto them with a
vertical + depth ramp, and keyframe light secondary motion into every clip so
the cape visibly trails while the character moves. The rest pose is untouched:
a game can replace these clips with cloth/bone physics.

``detect_cape_bones`` and ``cape_weights`` are pure numpy so unit tests can
import this module directly; ``apply_cape`` / ``animate_cape`` /
``render_cape_weights`` import bpy lazily.
"""

from __future__ import annotations

import math
import re

import numpy as np

ARM_TOKENS = ("clavicle", "upperarm", "lowerarm", "hand", "upper_arm", "forearm")
CAPE_RE = re.compile(r"cape_(\d+)_(\d+)$")


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def cape_bone_grid(bones):
    """(col_x ascending -> col index, joint z's top->hem, segs) from a bones dict."""
    cols = sorted({int(m.group(1)) for n in bones if (m := CAPE_RE.match(n))})
    segs = max(int(m.group(2)) for n in bones if (m := CAPE_RE.match(n)))
    # Column ids run character-left (+X) to right; x descending with the id.
    col_x = {c: float(np.mean([bones[f"cape_{c}_{s}"][0][0] for s in range(1, segs + 1)])) for c in cols}
    order = sorted(cols, key=lambda c: col_x[c])  # ascending x
    xs = np.array([col_x[c] for c in order])
    z_pts = [bones[f"cape_{cols[0]}_1"][0][2]] + [bones[f"cape_{cols[0]}_{s}"][1][2] for s in range(1, segs + 1)]
    return order, xs, np.array(z_pts), segs


def detect_cape_bones(V, J, cols=5, segs=4):
    """Detect cloth hanging behind the legs and lay out cape bone chains.

    Returns ``{cape_{c}_{s}: (head, tail)}`` as plain 3-tuples (c = 0..cols-1
    from the character's left (+X) to right, bone s spans joint s-1 -> s),
    or ``None`` when there is clearly no cape.
    """
    H = float(J["H"])
    leg_y = float(J["leg_y"])
    hip_z, sh_z = float(J["hip_z"]), float(J["sh_z"])

    # Cape candidates: clearly behind the body's leg/ankle depth line.
    C = V[(V[:, 2] >= 0.05 * H) & (V[:, 2] <= sh_z) & (V[:, 1] > leg_y + 0.05 * H)]
    if len(C) < 120:
        return None
    # A cape hangs material behind the legs: need a substantial part below the hips.
    if np.count_nonzero(C[:, 2] < hip_z) < max(40, int(0.25 * len(C))):
        return None

    hem_z = float(np.percentile(C[:, 2], 2))
    top_z = sh_z - 0.03 * H
    if top_z <= hem_z:
        return None
    x_lo, x_hi = np.percentile(C[:, 0], [3, 97])
    if x_hi - x_lo < 0.10 * H:
        return None

    band_x = 0.7 * (x_hi - x_lo) / cols
    band_z = 0.7 * (top_z - hem_z) / segs
    bones = {}
    for c in range(cols):  # c = 0 at the character's left (+X)
        cx = x_hi - (x_hi - x_lo) * c / (cols - 1)
        joints = []
        prev_y = None
        for s in range(segs + 1):
            z = top_z - (top_z - hem_z) * s / segs
            sel = C[(np.abs(C[:, 0] - cx) <= band_x) & (np.abs(C[:, 2] - z) <= band_z)]
            if len(sel) >= 5:
                y = float(np.percentile(sel[:, 1], 80))  # outer cape surface
            elif prev_y is not None:
                y = prev_y
            else:
                y = leg_y + 0.08 * H
            prev_y = y
            joints.append((float(cx), y - 0.01 * H, float(z)))  # sit just inside the cloth
        for s in range(1, segs + 1):
            bones[f"cape_{c}_{s}"] = (joints[s - 1], joints[s])
    return bones


def _smooth(w, adjacency, iters=4):
    """A few rounds of neighbour averaging over a mesh edge list (n_edges x 2)."""
    if adjacency is None or len(adjacency) == 0:
        return w
    e0, e1 = adjacency[:, 0], adjacency[:, 1]
    for _ in range(iters):
        acc = np.zeros_like(w)
        np.add.at(acc, e0, w[e1])
        np.add.at(acc, e1, w[e0])
        deg = np.zeros_like(w)
        np.add.at(deg, e0, 1.0)
        np.add.at(deg, e1, 1.0)
        w = np.where(deg > 0, 0.5 * w + 0.5 * acc / np.maximum(deg, 1.0), w)
    return w


def cape_weights(V, J, bones, existing, adjacency=None):
    """Blend cloth weights onto the cape bones.

    ``existing`` is ``(names, W)`` with W an (n_verts x n_bones) matrix.
    Returns ``(names_out, W_out)`` with the cape bones appended; rows normalised.
    """
    names, W = existing
    keep = [i for i, n in enumerate(names) if not n.startswith("cape_")]
    names = [names[i] for i in keep]
    W = np.asarray(W, dtype=np.float64)[:, keep].copy()
    if not bones:
        return names, W

    H = float(J["H"])
    leg_y = float(J["leg_y"])
    sh_z = float(J["sh_z"])
    top_z = sh_z - 0.03 * H

    # Cape factor: ramp down from the attachment line + require depth behind the body.
    vertical = _smoothstep(0.0, 1.0, (top_z - V[:, 2]) / (0.10 * H))
    depth = _smoothstep(leg_y + 0.02 * H, leg_y + 0.07 * H, V[:, 1])
    w = vertical * depth

    # Arms: only clearly-behind geometry leaves arm bones.
    dom = np.argmax(W, axis=1)
    is_arm = np.array([any(t in names[i] for t in ARM_TOKENS) for i in dom])
    w[is_arm] *= _smoothstep(leg_y + 0.06 * H, leg_y + 0.12 * H, V[is_arm, 1])

    w = _smooth(w, adjacency)

    # Spread w over the cape grid: 2 nearest columns x the bones around the joint line.
    order, xs, z_pts, segs = cape_bone_grid(bones)
    span = max(xs[-1] - xs[0], 1e-9)
    u = np.clip((V[:, 0] - xs[0]) / span, 0.0, 1.0) * (len(xs) - 1)
    c0 = np.floor(u).astype(int)
    cf = u - c0
    c0 = np.minimum(c0, len(xs) - 2)
    seg_h = (z_pts[0] - z_pts[-1]) / segs
    v = np.clip((z_pts[0] - V[:, 2]) / seg_h, 0.0, float(segs))
    s0 = np.floor(v).astype(int)
    sf = v - s0
    s0 = np.minimum(s0, segs - 1)

    new_names = names + [f"cape_{order[c]}_{s}" for c in range(len(xs)) for s in range(1, segs + 1)]
    Wc = np.zeros((len(V), len(xs) * segs))
    for ci, cw in ((c0, 1.0 - cf), (np.minimum(c0 + 1, len(xs) - 1), cf)):
        for sj, sw in ((s0, 1.0 - sf), (np.minimum(s0 + 1, segs), sf)):
            np.add.at(
                Wc,
                (np.arange(len(V)), ci * segs + np.clip(sj, 1, segs) - 1),
                w * cw * sw,
            )
    # Reindex cape columns: new_names order is (column slot, s); Wc indexed the same way.
    W *= (1.0 - w)[:, None]
    out = np.concatenate([W, Wc], axis=1)
    s = out.sum(axis=1, keepdims=True)
    empty = s[:, 0] <= 1e-9
    out = np.divide(out, np.maximum(s, 1e-9))
    if np.any(empty):
        out[empty, np.argmax(W[empty], axis=1)] = 1.0
    return new_names, out


def apply_cape(mesh, arm, J):
    """Recompute skin weights with the cape-bone blend and write them back."""
    import bpy  # noqa: F401

    from .common import log, mesh_vertices

    names = [g.name for g in mesh.vertex_groups]
    n = len(mesh.data.vertices)
    W = np.zeros((n, len(names)))
    for v in mesh.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    edges = np.empty(len(mesh.data.edges) * 2, dtype=np.int64)
    mesh.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    V = mesh_vertices(mesh)
    bones = {
        b.name: (tuple(arm.matrix_world @ b.head_local), tuple(arm.matrix_world @ b.tail_local))
        for b in arm.data.bones
        if b.name.startswith("cape_")
    }
    names, W = cape_weights(V, J, bones, (names, W), adjacency=edges)

    idx = {bn: i for i, bn in enumerate(names)}
    for bn in names:
        if bn not in mesh.vertex_groups:
            mesh.vertex_groups.new(name=bn)
    moved = 0
    for vi in range(n):
        row = W[vi]
        top = np.argsort(row)[::-1][:4]  # Unity skins 4 bones per vertex
        total = row[top].sum()
        if total <= 1e-4:
            continue
        if any(names[i].startswith("cape_") for i in top):
            moved += 1
        for i in top:
            wt = float(row[i] / total)
            if wt > 1e-3:
                mesh.vertex_groups[names[i]].add([vi], wt, "REPLACE")
    # Drop stale weights a vertex no longer uses (influence fell below 1e-3).
    for vi in range(n):
        keep = {names[i] for i in np.argsort(W[vi])[::-1][:4] if W[vi, i] > 1e-3}
        for g in list(mesh.data.vertices[vi].groups):
            if mesh.vertex_groups[g.group].name not in keep:
                mesh.vertex_groups[g.group].remove([vi])
    ncape = sum(1 for bn in names if bn.startswith("cape_"))
    log(f"Cape weights: {moved} verts influenced by {ncape} cape bones")
    return idx


def animate_cape(arm, clips):
    """Layer light secondary-motion keys on the cape bones of every clip.

    Armature space: the character faces -Y, so positive X pitch lifts the cape
    *backwards* (streaming behind). Lower segments lag in phase; columns are
    slightly out of phase so the cloth doesn't move as one plank.
    """
    import bpy

    from .common import log
    from .procedural import Poser

    cape = [b.name for b in arm.pose.bones if CAPE_RE.match(b.name)]
    if not cape:
        return
    cols = sorted({int(CAPE_RE.match(b).group(1)) for b in cape})
    segs = max(int(CAPE_RE.match(b).group(2)) for b in cape)
    mid_c = (cols[-1] - cols[0]) / 2.0

    def lift_at(clip_name, t, p):
        """(base_lift_deg, osc_deg) for the root segment at phase p."""
        if clip_name == "Idle":
            return 2.0 + 2.0 * math.sin(p)
        if clip_name == "Walk":
            return 6.0 + 3.0 * math.sin(p)
        if clip_name == "Run":
            return 12.0 + 5.0 * math.sin(p)
        if clip_name == "Sprint":
            return 20.0 + 7.0 * math.sin(p)
        if clip_name == "Attack":
            if t < 0.35:  # wind-up: cloth drags then flares back
                return 18.0 * math.sin((t / 0.35) * math.pi * 0.5)
            if t < 0.65:  # strike: snaps forward
                k = (t - 0.35) / 0.30
                return 18.0 - 30.0 * (1.0 - (1.0 - k) ** 2)
            k = (t - 0.65) / 0.35
            return -12.0 * (1.0 - (1.0 - (1.0 - k) ** 2))
        return 8.0 + 5.0 * math.sin(p)

    poser = Poser(arm)
    for clip_name, (n_frames, _loop) in clips.items():
        act = bpy.data.actions.get(clip_name)
        if act is None:
            continue
        arm.animation_data_create()
        arm.animation_data.action = act
        step = max(1, n_frames // 24)
        for f in sorted(set(range(0, n_frames + 1, step)) | {0, n_frames}):
            t = f / max(1, n_frames)
            for c in cols:
                for s in range(1, segs + 1):
                    lag = 0.30 * s + 0.15 * (c - mid_c)  # hem lags, columns ripple
                    p = 2.0 * math.pi * t
                    base = lift_at(clip_name, t, p - lag)
                    gain = s / segs  # grows down the chain
                    sway = 2.5 * gain * math.sin(p - 0.35 * s - 0.5 * c)
                    poser.rot(f"cape_{c}_{s}", f, x=gain * base, z=sway)
    log(f"Animated cape ({len(cols)}x{segs} bones) across {len(clips)} clip(s)")


def render_cape_weights(mesh, arm, H, debug_dir, name):
    """Vertex-colour renders of the summed cape weight (side + back)."""
    import os

    import bpy

    from .render import aim, setup_render

    cape_groups = [i for i, g in enumerate(mesh.vertex_groups) if g.name.startswith("cape_")]
    if not cape_groups:
        return []
    w = np.zeros(len(mesh.data.vertices))
    for v in mesh.data.vertices:
        w[v.index] = sum(g.weight for g in v.groups if g.group in cape_groups)
    ca = mesh.data.color_attributes.get("cape_w") or mesh.data.color_attributes.new(
        name="cape_w", type="FLOAT_COLOR", domain="POINT"
    )
    rgba = np.stack([w, w, w, np.ones_like(w)], axis=1).ravel()
    ca.data.foreach_set("color", rgba)
    scene, cam = setup_render()
    scene.display.shading.color_type = "VERTEX"
    arm.animation_data.action = None
    shots = []
    for label, az in (("capeweights_side", 90), ("capeweights_back", 180)):
        aim(cam, H, az)
        scene.render.filepath = os.path.join(debug_dir, f"{name}_{label}.png")
        bpy.ops.render.render(write_still=True)
        shots.append(scene.render.filepath)
    scene.display.shading.color_type = "TEXTURE"
    mesh.data.color_attributes.remove(ca)
    return shots
