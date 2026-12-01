"""Stage 2 (runs INSIDE Blender): clean up a raw TripoSR mesh and export for Unity.

Invoked as:  blender -b --factory-startup --python blender_unity.py -- job.json

Job keys: obj, texture, out_dir, name, height, max_faces, formats, preview, front_axis
"""

import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector


def log(msg):
    print(f"[wam3dgen:blender] {msg}", flush=True)


def load_job():
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit("usage: blender -b --python blender_unity.py -- job.json")
    with open(argv[argv.index("--") + 1], encoding="utf-8") as f:
        return json.load(f)


def reset_scene():
    # Launched with --factory-startup; just empty the default scene.
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights):
        for block in list(coll):
            coll.remove(block)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1.0


def import_raw(obj_path):
    # Keep TripoSR's raw coordinates (Z-up) untouched: Y forward, Z up = identity.
    bpy.ops.wm.obj_import(filepath=obj_path, forward_axis="Y", up_axis="Z")
    objs = [o for o in bpy.context.selected_objects if o.type == "MESH"]
    if not objs:
        raise RuntimeError("OBJ import produced no mesh")
    obj = objs[0]
    bpy.context.view_layer.objects.active = obj
    return obj


def orient(obj, front_axis):
    """Rotate so the object's front faces Blender -Y (which becomes Unity +Z forward)."""
    angle = {"+x": -90.0, "-x": 90.0, "+y": 180.0, "-y": 0.0}[front_axis]
    obj.data.transform(Matrix.Rotation(math.radians(angle), 4, "Z"))


def cleanup(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    # The xatlas OBJ duplicates vertices along every UV seam, so each UV chart
    # looks like a separate island. Weld them first (UVs are per-loop in
    # Blender, so the texture layout survives).
    before = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    log(f"Welded UV seams: {before} -> {len(bm.verts)} verts")
    # Remove tiny floating islands (marching-cubes noise) but keep the main body.
    bm.verts.ensure_lookup_table()
    islands, seen = [], set()
    for v in bm.verts:
        if v.index in seen:
            continue
        stack, island = [v], []
        seen.add(v.index)
        while stack:
            cur = stack.pop()
            island.append(cur)
            for e in cur.link_edges:
                o = e.other_vert(cur)
                if o.index not in seen:
                    seen.add(o.index)
                    stack.append(o)
        islands.append(island)
    if len(islands) > 1:
        biggest = max(len(i) for i in islands)
        doomed = [v for i in islands if len(i) < biggest * 0.02 for v in i]
        if doomed:
            bmesh.ops.delete(bm, geom=doomed, context="VERTS")
            log(f"Removed {len(islands) - sum(1 for i in islands if len(i) >= biggest * 0.02)} floating fragments")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    for p in obj.data.polygons:
        p.use_smooth = True


def decimate(obj, max_faces):
    n = len(obj.data.polygons)
    if not max_faces or n <= max_faces:
        return
    mod = obj.modifiers.new("Decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = max_faces / n
    mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    log(f"Decimated {n} -> {len(obj.data.polygons)} faces")


def normalize(obj, height):
    """Scale to `height` metres, origin at bottom-centre (feet on the ground)."""
    co = [v.co for v in obj.data.vertices]
    mn = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
    mx = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
    h = mx.z - mn.z
    s = height / h if h > 1e-6 else 1.0
    offset = Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))
    obj.data.transform(Matrix.Diagonal((s, s, s, 1.0)) @ Matrix.Translation(-offset))
    obj.location = (0, 0, 0)
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)
    d = (mx - mn) * s
    log(f"Size (m): width {d.x:.3f}  depth {d.y:.3f}  height {d.z:.3f}")


def make_material(obj, tex_path, name):
    mat = bpy.data.materials.new(f"M_{name}")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.8
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.2
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path)
    tex.image.name = os.path.basename(tex_path)
    tex.location = (-400, 200)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def export(obj, out_dir, name, formats):
    paths = {}
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    obj.name = obj.data.name = name
    if "fbx" in formats:
        p = os.path.join(out_dir, f"{name}.fbx")
        bpy.ops.export_scene.fbx(
            filepath=p,
            use_selection=True,
            object_types={"MESH"},
            apply_unit_scale=True,
            apply_scale_options="FBX_SCALE_ALL",  # imports at scale 1 in Unity
            axis_forward="-Z",
            axis_up="Y",
            bake_space_transform=True,  # no -90 X rotation on the Unity object
            mesh_smooth_type="FACE",
            use_mesh_modifiers=True,
            add_leaf_bones=False,
            path_mode="STRIP",  # texture sits next to the FBX; Unity finds it by name
        )
        paths["fbx"] = p
    if "glb" in formats:
        p = os.path.join(out_dir, f"{name}.glb")
        bpy.ops.export_scene.gltf(filepath=p, use_selection=True, export_format="GLB", export_yup=True)
        paths["glb"] = p
    if "obj" in formats:
        p = os.path.join(out_dir, f"{name}.obj")
        bpy.ops.wm.obj_export(filepath=p, export_selected_objects=True, forward_axis="NEGATIVE_Z", up_axis="Y", path_mode="STRIP")
        paths["obj"] = p
    blend = os.path.join(out_dir, f"{name}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
    paths["blend"] = blend
    return paths


def render_preview(obj, out_png):
    """Fast Workbench turntable sheet: front, 3/4, side, back."""
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("W")
    scene.world = world
    h = obj.dimensions.z
    r = max(obj.dimensions) * 1.6
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    target = Vector((0, 0, h / 2))
    shots = []
    base, ext = os.path.splitext(out_png)
    for label, az in (("front", 0), ("threequarter", 45), ("side", 90), ("back", 180)):
        a = math.radians(az)
        cam.location = target + Vector((math.sin(a) * r, -math.cos(a) * r, h * 0.15))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        p = f"{base}_{label}{ext}"
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        shots.append(p)
    return shots


def main():
    job = load_job()
    reset_scene()
    obj = import_raw(job["obj"])
    log(f"Imported {len(obj.data.polygons)} faces")
    orient(obj, job.get("front_axis", "+x"))
    cleanup(obj)
    decimate(obj, job.get("max_faces", 20000))
    normalize(obj, float(job.get("height", 1.0)))
    make_material(obj, job["texture"], job["name"])
    paths = export(obj, job["out_dir"], job["name"], job.get("formats", ["fbx"]))
    if job.get("preview"):
        paths["preview"] = render_preview(obj, os.path.join(job["out_dir"], f"{job['name']}_preview.png"))
    with open(os.path.join(job["out_dir"], f"{job['name']}_result.json"), "w", encoding="utf-8") as f:
        json.dump(paths, f, indent=2)
    log("Done: " + ", ".join(f"{k}={v}" for k, v in paths.items() if k != "preview"))


main()
