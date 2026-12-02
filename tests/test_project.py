"""The TripoSR camera mapping in project.py was verified on real data (see AGENTS.md).

These tests pin it so a refactor can't silently flip or mis-scale the projection.
"""

import math

import numpy as np

from wam3dgen.project import CAM_DISTANCE, CAM_FOVY_DEG, _camera, _project


def test_front_camera_is_on_plus_x_with_y_to_the_right():
    pos, right, up, fwd = _camera(0.0)
    np.testing.assert_allclose(pos, [CAM_DISTANCE, 0, 0], atol=1e-9)
    np.testing.assert_allclose(fwd, [-1, 0, 0], atol=1e-9)
    np.testing.assert_allclose(right, [0, 1, 0], atol=1e-9)  # image columns grow toward world +Y
    np.testing.assert_allclose(up, [0, 0, 1], atol=1e-9)


def test_back_camera_mirrors_right_axis():
    _, right, _, fwd = _camera(180.0)
    np.testing.assert_allclose(fwd, [1, 0, 0], atol=1e-9)
    np.testing.assert_allclose(right, [0, -1, 0], atol=1e-9)


def test_projection_matches_pinhole_model():
    cam = _camera(0.0)
    fn = 1.0 / math.tan(math.radians(CAM_FOVY_DEG) / 2)
    P = np.array([[0.0, 0.1, 0.2], [0.0, 0.0, 0.0]])
    xn, yn, z = _project(P, cam)
    np.testing.assert_allclose(z, [CAM_DISTANCE, CAM_DISTANCE])
    np.testing.assert_allclose(xn, [fn * 0.1 / CAM_DISTANCE, 0.0])
    np.testing.assert_allclose(yn, [fn * 0.2 / CAM_DISTANCE, 0.0])
