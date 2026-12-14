"""Stage 2 (runs INSIDE Blender): clean up a raw TripoSR mesh and export it for Unity.

Invoked as:  blender -b --factory-startup --python export_unity.py -- job.json

Job keys: obj, texture, out_dir, name, height, max_faces, formats, preview, front_axis,
          smooth, rebake, texture_size, sculpt, micro

With `rebake` (default on) the decimated mesh gets a clean new UV layout and its
albedo + tangent-space normal map are baked from the full-detail mesh in Cycles
(GPU when available, else CPU). `sculpt` / `micro` (0 = off) add shader bump
layers to the high mesh before that bake, so painted relief and procedural
micro-grain land in the normal map (wam_bl.sculpt).
"""

import json
import math
import os
import shutil
import sys
import time

# Blender runs this file directly; make the sibling ``wam_bl`` package importable.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from wam_bl.common import load_job  # noqa: E402
from wam_bl.common import log as _log  # noqa: E402
from wam_bl.sculpt import add_detail, detail_params  # noqa: E402


def log(msg):
    _log(msg, tag="blender")


class Timer:
    """``with Timer("Baked"):`` logs how long a stage took."""

    def __init__(self, label):
        self.label = label

    def __enter__(self):
        self.t = time.time()
        return self

    def __exit__(self, *exc):
        if exc[0] is None:
            log(f"  {self.label}: {time.time() - self.t:.1f}s")


def use_gpu_for_cycles(scene):
    """Bake on the GPU when Cycles can see one (OptiX, then CUDA); else stay on CPU."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except KeyError:
        return "CPU"
    for backend in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
        except (TypeError, ValueError):
            continue
        gpus = [d for d in prefs.devices if d.type == backend]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            return backend
    return "CPU"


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


def smooth(obj, iterations):
    """Take the marching-cubes 'stair step' noise off without losing the shape."""
    if iterations <= 0:
        return
    mod = obj.modifiers.new("Smooth", "LAPLACIANSMOOTH")
    mod.iterations = iterations
    mod.lambda_factor = 0.5
    mod.use_volume_preserve = True
    mod.use_normalized = True
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)
    log(f"Smoothed ({iterations} iterations)")


def duplicate(obj, name):
    dup = obj.copy()
    dup.data = obj.data.copy()
    dup.name = name
    bpy.context.scene.collection.objects.link(dup)
    return dup


def unwrap(obj):
    """Fresh, compact UV layout for the low-poly mesh.

    Smart UV Project on a noisy scanned-looking surface shatters into thousands
    of tiny islands. So we unwrap a heavily smoothed copy (same topology, calm
    normals -> large islands) and copy its UVs back loop-for-loop.
    """
    me = obj.data
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    me.uv_layers.new(name="UVMap")
    tmp = duplicate(obj, "uv_tmp")
    mod = tmp.modifiers.new("Relax", "SMOOTH")
    mod.factor = 1.0
    mod.iterations = 40
    bpy.ops.object.select_all(action="DESELECT")
    tmp.select_set(True)
    bpy.context.view_layer.objects.active = tmp
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004, area_weight=0.0, scale_to_bounds=True)
    try:  # tighter packing where available
        bpy.ops.uv.pack_islands(margin=0.004, rotate=True)
    except Exception:
        pass
    bpy.ops.object.mode_set(mode="OBJECT")
    src, dst = tmp.data.uv_layers[0].data, me.uv_layers[0].data
    uvs = [0.0] * (len(src) * 2)
    src.foreach_get("uv", uvs)
    dst.foreach_set("uv", uvs)
    bpy.data.objects.remove(tmp, do_unlink=True)
    log("Unwrapped low-poly UVs")


def bake_maps(high, low, out_dir, name, res):
    """Bake albedo and tangent normals from `high` onto `low` (Cycles, CPU)."""
    scene = bpy.context.scene
    try:
        scene.render.engine = "CYCLES"
    except TypeError as e:
        raise RuntimeError(f"Cycles not available: {e}") from e
    log(f"Cycles bake device: {use_gpu_for_cycles(scene)}")
    scene.cycles.samples = 4
    bake = scene.render.bake
    bake.use_selected_to_active = True
    bake.use_cage = False
    dims = high.dimensions
    size = max(dims)
    bake.cage_extrusion = size * 0.01
    bake.max_ray_distance = size * 0.03
    bake.margin = max(4, res // 256)

    mat = bpy.data.materials.new(f"Bake_{name}")
    mat.use_nodes = True
    low.data.materials.clear()
    low.data.materials.append(mat)
    nt = mat.node_tree
    paths = {}
    for kind, colorspace in (("albedo", "sRGB"), ("normal", "Non-Color")):
        img = bpy.data.images.new(f"{name}_{kind}", res, res, alpha=False, float_buffer=(kind == "normal"))
        img.colorspace_settings.name = colorspace
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        for n in nt.nodes:
            n.select = False
        node.select = True
        nt.nodes.active = node
        bpy.ops.object.select_all(action="DESELECT")
        high.select_set(True)
        low.select_set(True)
        bpy.context.view_layer.objects.active = low
        if kind == "albedo":
            bake.use_pass_direct = bake.use_pass_indirect = False
            bake.use_pass_color = True
            bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_clear=True, margin=bake.margin)
        else:
            bake.normal_space = "TANGENT"
            bpy.ops.object.bake(type="NORMAL", use_clear=True, margin=bake.margin)
        p = os.path.join(out_dir, f"{name}_{kind}.png")
        img.filepath_raw = p
        img.file_format = "PNG"
        if kind == "normal":
            # 16-bit avoids banding on smooth curvature.
            scene.render.image_settings.color_depth = "16"
            img.save_render(p, scene=scene)
            scene.render.image_settings.color_depth = "8"
        else:
            img.save()
        paths[kind] = p
        log(f"Baked {kind} {res}px")
    bpy.data.materials.remove(mat)
    return paths


def decimate(obj, max_faces):
    n = len(obj.data.polygons)
    if not max_faces or n <= max_faces:
        return
    bpy.context.view_layer.objects.active = obj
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


def make_material(obj, tex_path, name, normal_path=None):
    mat = bpy.data.materials.new(f"M_{name}")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    # Lighting is already painted into the colours: keep the surface matte.
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    tex.image.name = os.path.basename(tex_path)
    tex.location = (-400, 200)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if normal_path:
        ntex = nt.nodes.new("ShaderNodeTexImage")
        ntex.image = bpy.data.images.load(normal_path, check_existing=True)
        ntex.image.name = os.path.basename(normal_path)
        ntex.image.colorspace_settings.name = "Non-Color"
        ntex.location = (-600, -200)
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-250, -200)
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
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
        bpy.ops.wm.obj_export(
            filepath=p, export_selected_objects=True, forward_axis="NEGATIVE_Z", up_axis="Y", path_mode="STRIP"
        )
        paths["obj"] = p
    blend = os.path.join(out_dir, f"{name}.blend")
    bpy.context.preferences.filepaths.save_version = 0  # no .blend1 backups
    bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
    paths["blend"] = blend
    return paths


def _eevee_id():
    """This Blender build's EEVEE engine identifier, or None."""
    items = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items
    ids = [i.identifier for i in items]
    return next((i for i in ids if "EEVEE" in i), None)


def render_preview(obj, out_png):
    """Turntable sheet: front, 3/4, side, back.

    EEVEE when available (it honours the baked normal map, so the sculpt relief
    reads); falls back to flat Workbench otherwise.
    """
    scene = bpy.context.scene
    h = obj.dimensions.z
    r = max(obj.dimensions) * 1.6
    target = Vector((0, 0, h / 2))

    def sun(name, energy, direction):
        data = bpy.data.lights.new(name, "SUN")
        data.energy = energy
        lamp = bpy.data.objects.new(name, data)
        scene.collection.objects.link(lamp)
        lamp.rotation_euler = Vector(direction).to_track_quat("-Z", "Y").to_euler()
        return lamp

    world = bpy.data.worlds.new("W")
    scene.world = world
    eevee = _eevee_id()
    if eevee:
        scene.render.engine = eevee
        # Simple key + fill so the relief shadows read on the matte material.
        sun("Key", 4.0, (-1.0, -0.6, -0.8))  # grazing key so the relief shadows read
        sun("Fill", 0.8, (0.9, -0.3, -0.4))
        world.use_nodes = True
        bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        bg.inputs["Color"].default_value = (0.28, 0.28, 0.28, 1.0)
        bg.inputs["Strength"].default_value = 0.4
    else:
        log("EEVEE unavailable; preview falls back to Workbench (no normal-map relief)")
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "TEXTURE"
        scene.display.shading.show_specular_highlight = False  # material is matte
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.film_transparent = False
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    shots = []
    base, ext = os.path.splitext(out_png)
    for label, az in (("front", 0), ("threequarter", 45), ("side", 90), ("back", 180)):
        a = math.radians(az)
        cam.location = target + Vector((math.sin(a) * r, -math.cos(a) * r, h * 0.15))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        p = f"{base}_{label}{ext}"
        scene.render.filepath = p
        try:
            bpy.ops.render.render(write_still=True)
        except Exception:
            if not eevee or scene.render.engine == "BLENDER_WORKBENCH":
                raise
            log("EEVEE render failed; retrying previews with Workbench")
            scene.render.engine = "BLENDER_WORKBENCH"
            scene.display.shading.light = "STUDIO"
            scene.display.shading.color_type = "TEXTURE"
            scene.display.shading.show_specular_highlight = False
            bpy.ops.render.render(write_still=True)
        shots.append(p)
    return shots


def main():
    job = load_job()
    t0 = time.time()
    reset_scene()
    obj = import_raw(job["obj"])
    log(f"Imported {len(obj.data.polygons)} faces")
    orient(obj, job.get("front_axis", "+x"))
    with Timer("clean-up + smooth"):
        cleanup(obj)
        smooth(obj, int(job.get("smooth", 2)))
    name = job["name"]
    n_before = len(obj.data.polygons)
    max_faces = job.get("max_faces", 20000)
    rebake = job.get("rebake", True) and max_faces and n_before > max_faces
    normal_path = None
    if rebake:
        high = obj
        make_material(high, job["texture"], name + "_src")
        sculpt_params = detail_params(
            max(high.dimensions),
            sculpt=float(job.get("sculpt", 1.0)),
            micro=float(job.get("micro", 1.0)),
        )
        # Bump layers on the high material's shading normal get transferred to
        # the low mesh's tangent normal map by the NORMAL bake below.
        add_detail(high.data.materials[0], sculpt_params)
        obj = duplicate(high, name)
        with Timer("decimate + unwrap"):
            decimate(obj, max_faces)
            unwrap(obj)
        with Timer("bake"):
            maps = bake_maps(high, obj, job["out_dir"], name, int(job.get("texture_size", 2048)))
        bpy.data.objects.remove(high, do_unlink=True)
        texture, normal_path = maps["albedo"], maps["normal"]
    else:
        decimate(obj, max_faces)
        if float(job.get("sculpt", 1.0)) > 0 or float(job.get("micro", 1.0)) > 0:
            log("Sculpt/micro detail needs a bake (decimation); skipping it")
        texture = os.path.join(job["out_dir"], f"{name}_albedo.png")
        if os.path.abspath(job["texture"]) != os.path.abspath(texture):
            shutil.copy2(job["texture"], texture)  # must sit next to the FBX
    normalize(obj, float(job.get("height", 1.0)))
    make_material(obj, texture, name, normal_path)
    with Timer("export"):
        paths = export(obj, job["out_dir"], job["name"], job.get("formats", ["fbx"]))
    if job.get("preview"):
        with Timer("previews"):
            paths["preview"] = render_preview(obj, os.path.join(job["out_dir"], f"{job['name']}_preview.png"))
    with open(os.path.join(job["out_dir"], f"{job['name']}_result.json"), "w", encoding="utf-8") as f:
        json.dump(paths, f, indent=2)
    log(
        f"Blender stage {time.time() - t0:.1f}s. Done: "
        + ", ".join(f"{k}={v}" for k, v in paths.items() if k != "preview")
    )


if __name__ == "__main__":
    main()
