"""Fallback built-in clips (``--anim procedural``): simple keyframed Idle / Walk / Attack."""

from __future__ import annotations

import math

import bpy
from mathutils import Euler, Quaternion, Vector

from .common import FPS, log, new_action

CLIPS = {  # name: (frames, loop)
    "Idle": (48, True),
    "Walk": (16, True),
    "Attack": (14, False),
}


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
            thigh = -34.0 * math.sin(q)  # forward swing is negative
            knee = 8.0 + 52.0 * max(0.0, math.sin(q + 1.35)) ** 1.5  # bend while swinging through
            foot = -0.55 * (thigh + knee) + 8.0 * max(0.0, -math.sin(q))  # toe-off push
            poser.rot(f"thigh.{side}", f, x=thigh)
            poser.rot(f"shin.{side}", f, x=knee)
            poser.rot(f"foot.{side}", f, x=foot)
            arm_sw = 30.0 * math.sin(q)  # opposite to the same-side leg
            poser.rot(f"upper_arm.{side}", f, x=-arm_sw)
            poser.rot(f"forearm.{side}", f, x=-22.0 - 18.0 * max(0.0, math.sin(q)))
            poser.rot(f"hand.{side}", f)


def make_attack(poser, H):
    """Overhead right-hand strike with a forward step: windup -> strike -> recover."""
    keys = [  # frame, pose dict
        (0, {}),
        (
            4,
            {
                "spine": (6, 0, 18),
                "chest": (8, 0, 22),
                "head": (-4, 0, -14),
                "upper_arm.R": (-150, 0, -10),
                "forearm.R": (-55, 0, 0),
                "upper_arm.L": (-25, 0, 10),
                "forearm.L": (-40, 0, 0),
                "thigh.L": (-10, 0, 0),
                "shin.L": (14, 0, 0),
                "thigh.R": (8, 0, 0),
                "shin.R": (10, 0, 0),
                "_hips": -0.025,
            },
        ),
        (
            7,
            {
                "spine": (-16, 0, -14),
                "chest": (-14, 0, -20),
                "head": (8, 0, 10),
                "upper_arm.R": (-35, 0, 15),
                "forearm.R": (-8, 0, 0),
                "upper_arm.L": (20, 0, 0),
                "forearm.L": (-30, 0, 0),
                "thigh.L": (-32, 0, 0),
                "shin.L": (28, 0, 0),
                "foot.L": (4, 0, 0),
                "thigh.R": (16, 0, 0),
                "shin.R": (8, 0, 0),
                "_hips": -0.045,
            },
        ),
        (
            9,
            {
                "spine": (-14, 0, -10),
                "chest": (-10, 0, -14),
                "head": (6, 0, 6),
                "upper_arm.R": (-25, 0, 12),
                "forearm.R": (-12, 0, 0),
                "upper_arm.L": (14, 0, 0),
                "forearm.L": (-28, 0, 0),
                "thigh.L": (-28, 0, 0),
                "shin.L": (26, 0, 0),
                "thigh.R": (14, 0, 0),
                "shin.R": (8, 0, 0),
                "_hips": -0.04,
            },
        ),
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
