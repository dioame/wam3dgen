"""Rigged FBX / GLB / .blend export."""

from __future__ import annotations

import math
import os

import bpy

# Verified in real Unity (tests/run_unity_rig_test.py): without this turn rigged characters
# face -Z and walk backwards. Changing axis_forward instead has no effect in Unity.
FBX_TURN_DEG = 180.0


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
        arm.rotation_euler = (0.0, 0.0, math.radians(FBX_TURN_DEG))
        bpy.context.view_layer.update()
        bpy.ops.export_scene.fbx(
            filepath=p,
            use_selection=True,
            object_types={"ARMATURE", "MESH"},
            apply_unit_scale=True,
            apply_scale_options="FBX_SCALE_ALL",
            axis_forward="-Z",
            axis_up="Y",
            bake_space_transform=False,
            mesh_smooth_type="FACE",
            add_leaf_bones=False,
            primary_bone_axis="Y",
            secondary_bone_axis="X",
            armature_nodetype="NULL",
            bake_anim=True,
            bake_anim_use_all_actions=True,
            bake_anim_use_nla_strips=False,
            bake_anim_force_startend_keying=True,
            bake_anim_simplify_factor=0.0,
            path_mode="STRIP",
        )
        arm.rotation_euler = (0.0, 0.0, 0.0)  # GLB / .blend keep the normal orientation
        bpy.context.view_layer.update()
        paths["fbx"] = p
    if "glb" in formats:
        p = os.path.join(out_dir, f"{name}.glb")
        bpy.ops.export_scene.gltf(
            filepath=p,
            use_selection=True,
            export_format="GLB",
            export_yup=True,
            export_animations=True,
            export_animation_mode="ACTIONS",
        )
        paths["glb"] = p
    blend = os.path.join(out_dir, f"{name}.blend")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=blend, compress=True)
    paths["blend"] = blend
    return paths
