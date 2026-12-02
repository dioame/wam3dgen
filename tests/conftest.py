"""Shared fixtures. Unit tests here are fast and need no GPU, Blender or Unity.

Real-Unity checks live in ``run_unity_rig_test.py`` (run it explicitly; it is not
collected by pytest because it needs a Unity install and rigged outputs).
"""

import numpy as np
import pytest
from PIL import Image


def figure(canvas: np.ndarray, x0: int, x1: int, y0: int, y1: int, color=(180, 60, 40)) -> None:
    """Paint a solid 'character' rectangle into an RGB canvas."""
    canvas[y0:y1, x0:x1] = color


@pytest.fixture
def white_canvas():
    def make(w=600, h=400):
        return np.full((h, w, 3), 255, np.uint8)

    return make


@pytest.fixture
def to_img():
    return lambda arr: Image.fromarray(arr)
