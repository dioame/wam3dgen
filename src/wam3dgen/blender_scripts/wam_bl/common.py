"""Shared helpers for the Blender-side scripts: logging, job files, mesh access, actions."""

from __future__ import annotations

import json
import sys

import bpy
import numpy as np

FPS = 24


def mesh_vertices(obj):
    me = obj.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    mw = np.array(obj.matrix_world)
    return co @ mw[:3, :3].T + mw[:3, 3]


def new_action(arm, name):
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    return act


def log(msg, tag="rig"):
    """Print with the ``[wam3dgen:<tag>]`` prefix the host process filters on."""
    print(f"[wam3dgen:{tag}] {msg}", flush=True)


def load_job():
    """The job dict passed as ``blender ... --python <script> -- <job.json>``."""
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit("usage: blender -b --python <script> -- job.json")
    with open(argv[argv.index("--") + 1], encoding="utf-8") as f:
        return json.load(f)
