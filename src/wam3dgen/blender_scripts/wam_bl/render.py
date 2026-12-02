"""Debug renders (skeleton overlay + animation frames) and the pixel-exact front render for pose detection."""

from __future__ import annotations

import math
import os

import bpy
from mathutils import Quaternion, Vector

from .common import mesh_vertices

FRONT_RES = 1024

FRONT_SCALE = 1.15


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
    for h, t in P.values():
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
    for clip, fracs, az in (
        ("Run", (0, 0.25, 0.5, 0.75), 90),
        ("Sprint", (0, 0.25, 0.5, 0.75), 90),
        ("Walk", (0, 0.25, 0.5, 0.75), 90),
        ("Walk", (0, 0.25, 0.5, 0.75), 30),
        ("Attack", (0, 0.3, 0.5, 0.7), 60),
        ("Idle", (0, 0.5), 30),
    ):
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


def render_front(mesh, path):
    """Level orthographic front render: pixel (px, py) -> world (x, z) exactly."""
    V = mesh_vertices(mesh)
    H = float(V[:, 2].max())
    scene, cam = setup_render(FRONT_RES)
    scene.render.film_transparent = False
    aim(cam, H, 0, scale=FRONT_SCALE, elev=0.0)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return {"H": H, "ortho_scale": H * FRONT_SCALE, "res": FRONT_RES, "cx": float(cam.location.x), "cz": H / 2}
