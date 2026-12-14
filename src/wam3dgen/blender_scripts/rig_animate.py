"""Stage 3 (runs INSIDE Blender): auto-rig a humanoid and give it real animation clips.

Invoked as:  blender -b --factory-startup --python rig_animate.py -- job.json

Job keys: blend, out_dir, name, formats, debug_dir, front_json, keypoints, anim,
          m2m_dir, run_clip, wings, cape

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
import os
import sys

# Blender runs this file directly; make the sibling ``wam_bl`` package importable.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
from mathutils import Matrix  # noqa: E402

from wam_bl.cape import animate_cape, apply_cape, render_cape_weights  # noqa: E402
from wam_bl.common import FPS, load_job, log, mesh_vertices  # noqa: E402
from wam_bl.joints import apply_keypoints, estimate_joints, pixels_to_world  # noqa: E402
from wam_bl.mesh2motion import build_m2m_clips, walk_speed_per_height  # noqa: E402
from wam_bl.procedural import build_clips  # noqa: E402
from wam_bl.render import debug_renders, render_front  # noqa: E402
from wam_bl.rig_export import export  # noqa: E402
from wam_bl.skeleton import build_armature, skin  # noqa: E402
from wam_bl.wings import animate_wings  # noqa: E402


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
    arm, P = build_armature(
        J,
        name,
        style="m2m" if anim == "mesh2motion" else "wam",
        V=V,
        wings=job.get("wings", "auto"),
        cape=job.get("cape", False),
    )
    skin(mesh, arm)
    if any(b.name.startswith("cape_") for b in arm.data.bones):
        apply_cape(mesh, arm, J)
    clips = (
        build_m2m_clips(arm, J["H"], m2m_dir, job.get("run_clip", "jog"))
        if anim == "mesh2motion"
        else build_clips(arm, J["H"])
    )
    animate_wings(arm, clips)
    animate_cape(arm, clips)
    wsph = walk_speed_per_height(arm, J["H"], "Walk")
    log(f"Walk natural speed {wsph * J['H']:.2f} m/s ({wsph:.2f} heights/s)")
    speeds = {}
    for gait in ("Run", "Sprint"):
        if gait in bpy.data.actions:
            speeds[gait] = walk_speed_per_height(arm, J["H"], gait)
            log(f"{gait} natural speed {speeds[gait] * J['H']:.2f} m/s ({speeds[gait]:.2f} heights/s)")
    arm.animation_data.action = bpy.data.actions["Idle"]
    shots = debug_renders(arm, mesh, P, J["H"], job["debug_dir"], name)
    shots += render_cape_weights(mesh, arm, J["H"], job["debug_dir"], name)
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
        "cape_bones": [b.name for b in arm.data.bones if b.name.startswith("cape_")],
        "files": paths,
        "debug": shots,
    }
    with open(os.path.join(job["out_dir"], f"{name}_rig.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    log("Done: " + ", ".join(f"{k}={v}" for k, v in paths.items()))


if __name__ == "__main__":
    main()
