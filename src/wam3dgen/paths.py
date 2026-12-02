"""Repository paths, in one place.

Everything that needs to find vendored code, assets or the Unity playground
imports from here instead of re-deriving paths from ``__file__``.
"""

from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT = PACKAGE_DIR.parents[1]

THIRD_PARTY = ROOT / "third_party"
TRIPOSR_DIR = THIRD_PARTY / "TripoSR"
MESH2MOTION_HUMAN = THIRD_PARTY / "mesh2motion" / "human"

# Scripts that run INSIDE Blender (bpy + stdlib + numpy only).
BLENDER_SCRIPTS = PACKAGE_DIR / "blender_scripts"
EXPORT_SCRIPT = BLENDER_SCRIPTS / "export_unity.py"
RIG_SCRIPT = BLENDER_SCRIPTS / "rig_animate.py"
POSE_SCRIPT = PACKAGE_DIR / "pose_detect.py"

PLAYGROUND = ROOT / "unity-playground"
DOCS_IMAGES = ROOT / "docs" / "images"
DEFAULT_INPUT = ROOT / "input"
DEFAULT_OUTPUT = ROOT / "output"
