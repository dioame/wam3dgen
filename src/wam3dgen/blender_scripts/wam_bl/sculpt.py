"""Shader-level 'sculpted' detail: bump layers baked into the normal map.

The Cycles selected-to-active NORMAL bake transfers the high mesh's *shading*
normal, so Bump nodes wired into the high material's Principled BSDF end up in
``<name>_normal.png`` -- surface relief and micro-grain without extra geometry
and without UV seams (the micro layer uses 3D texture coordinates).

``detail_params`` is pure maths (no bpy) so unit tests can import this module
directly; ``add_detail`` imports bpy lazily.
"""

from __future__ import annotations

RELIEF_FRACTION = 0.008  # bump distance, as a fraction of the mesh's max dimension
MICRO_FRACTION = 0.0015
FINE_NOISE_SCALE = 150.0  # noise 'Scale' when the mesh spans ~1 raw unit
WEAR_NOISE_SCALE = 35.0


def detail_params(size, sculpt=1.0, micro=1.0):
    """Bump distances and noise scales, relative to the mesh's max dimension.

    ``sculpt`` scales the albedo-derived relief layer (dark painted details read
    as recessed), ``micro`` the procedural grain layer. 0 disables that layer.
    """
    size = max(float(size), 1e-9)
    return {
        "relief_distance": RELIEF_FRACTION * size * max(sculpt, 0.0),
        "micro_distance": MICRO_FRACTION * size * max(micro, 0.0),
        "fine_scale": FINE_NOISE_SCALE / size,
        "wear_scale": WEAR_NOISE_SCALE / size,
    }


def add_detail(mat, params):
    """Wire texture-relief + micro-noise Bump nodes into `mat`'s Principled BSDF.

    Returns a list of the layer names actually added ('relief', 'micro').
    """
    import bpy  # noqa: F401  (Blender only)

    from .common import log

    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    links = nt.links

    prev_normal = None  # output socket of the last Bump, or None -> flat input
    added = []

    if params["relief_distance"] > 0:
        # The albedo is linked to Base Color; its luminance is the height map,
        # so painted seams / stitches / cracks read as recessed.
        albedo = next(l.from_node for l in bsdf.inputs["Base Color"].links if l.from_node.type == "TEX_IMAGE")
        rgb2bw = nt.nodes.new("ShaderNodeRGBToBW")
        rgb2bw.location = (albedo.location.x + 220, albedo.location.y - 200)
        links.new(albedo.outputs["Color"], rgb2bw.inputs["Color"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 1.0
        bump.inputs["Distance"].default_value = params["relief_distance"]
        bump.location = (rgb2bw.location.x + 220, rgb2bw.location.y)
        links.new(rgb2bw.outputs["Val"], bump.inputs["Height"])
        prev_normal = bump.outputs["Normal"]
        added.append("relief")

    if params["micro_distance"] > 0:
        texcoord = nt.nodes.new("ShaderNodeTexCoord")
        texcoord.location = (-800, -500)
        fine = nt.nodes.new("ShaderNodeTexNoise")
        fine.noise_dimensions = "3D"
        fine.inputs["Scale"].default_value = params["fine_scale"]
        fine.inputs["Detail"].default_value = 8.0
        fine.inputs["Roughness"].default_value = 0.6
        fine.location = (-580, -450)
        links.new(texcoord.outputs["Object"], fine.inputs["Vector"])
        wear = nt.nodes.new("ShaderNodeTexNoise")
        wear.noise_dimensions = "3D"
        wear.inputs["Scale"].default_value = params["wear_scale"]
        wear.inputs["Detail"].default_value = 5.0
        wear.inputs["Roughness"].default_value = 0.65
        wear.location = (-580, -650)
        links.new(texcoord.outputs["Object"], wear.inputs["Vector"])
        mix = nt.nodes.new("ShaderNodeMixRGB")
        mix.blend_type = "MULTIPLY"
        mix.inputs["Fac"].default_value = 1.0
        mix.location = (-340, -520)
        links.new(fine.outputs["Fac"], mix.inputs[1])
        links.new(wear.outputs["Fac"], mix.inputs[2])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 1.0
        bump.inputs["Distance"].default_value = params["micro_distance"]
        bump.location = (-100, -500)
        links.new(mix.outputs["Color"], bump.inputs["Height"])
        if prev_normal is not None:
            links.new(prev_normal, bump.inputs["Normal"])
        prev_normal = bump.outputs["Normal"]
        added.append("micro")

    if prev_normal is not None:
        links.new(prev_normal, bsdf.inputs["Normal"])
    if added:
        log(
            f"Sculpt detail: {', '.join(added)} (relief {params['relief_distance']:.5f}, "
            f"micro {params['micro_distance']:.5f}, fine x{params['fine_scale']:.0f})",
            tag="blender",
        )
    return added
