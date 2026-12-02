import numpy as np
from conftest import figure

from wam3dgen.preprocess import border_bg, clean_alpha, dark_bg_cutout, split_turnaround, upscale_cutout


def test_border_bg_uniform(white_canvas):
    bg, uniform = border_bg(white_canvas().astype(np.int32))
    assert tuple(bg) == (255, 255, 255) and uniform == 1.0


def test_single_subject_is_not_split(white_canvas, to_img):
    c = white_canvas(400, 400)
    figure(c, 150, 250, 50, 350)
    front, side, back = split_turnaround(to_img(c))
    assert side is None and back is None and front.size == (400, 400)


def test_three_view_sheet_is_split(white_canvas, to_img):
    c = white_canvas(900, 400)
    for x0 in (60, 360, 660):
        figure(c, x0, x0 + 180, 40, 360)
    front, side, back = split_turnaround(to_img(c))
    assert side is not None and back is not None
    assert front.size[0] < 400 and back.size[0] < 400


def test_two_view_sheet_is_front_and_back(white_canvas, to_img):
    c = white_canvas(800, 400)
    for x0 in (100, 500):
        figure(c, x0, x0 + 200, 40, 360)
    front, side, back = split_turnaround(to_img(c))
    assert side is None and back is not None


def _rgba_from(canvas, fg_box):
    rgba = np.dstack([canvas, np.zeros(canvas.shape[:2], np.uint8)])
    x0, x1, y0, y1 = fg_box
    rgba[y0:y1, x0:x1, 3] = 255
    return rgba


def test_clean_alpha_removes_enclosed_background_gap(white_canvas, to_img):
    """rembg keeps white background seen through a gap; it must become transparent."""
    c = white_canvas(400, 400)
    figure(c, 100, 300, 100, 300)
    c[170:230, 170:230] = 255  # background visible through a hole in the object
    cut = to_img(_rgba_from(c, (100, 300, 100, 300)))  # rembg-like: whole box opaque
    out = np.asarray(clean_alpha(cut, to_img(c), fill_bg_holes=True, strip_thin=0))
    assert out[200, 200, 3] == 0  # gap removed
    assert out[120, 120, 3] == 255  # object kept


def test_clean_alpha_strip_thin_removes_strokes(white_canvas, to_img):
    c = white_canvas(400, 400)
    figure(c, 150, 250, 100, 300)
    rgba = _rgba_from(c, (150, 250, 100, 300))
    rgba[50, 20:380, 3] = 255  # 1 px decorative line
    rgba[50, 20:380, :3] = 0
    out = np.asarray(clean_alpha(to_img(rgba), to_img(rgba), fill_bg_holes=False, strip_thin=2))
    assert out[50, 200, 3] == 0 and out[200, 200, 3] == 255


def test_clean_alpha_drops_specks(white_canvas, to_img):
    c = white_canvas(400, 400)
    figure(c, 100, 300, 100, 300)
    rgba = _rgba_from(c, (100, 300, 100, 300))
    rgba[10:13, 10:13, 3] = 255  # tiny speck
    out = np.asarray(clean_alpha(to_img(rgba), to_img(c), fill_bg_holes=False, strip_thin=0))
    assert out[11, 11, 3] == 0


def test_dark_bg_cutout_keeps_dark_subject():
    c = np.zeros((400, 400, 3), np.uint8)
    c[100:300, 150:250] = (40, 40, 45)  # dark figure on black: rembg would eat it
    from PIL import Image

    out = dark_bg_cutout(Image.fromarray(c), fill_bg_holes=True)
    a = np.asarray(out)[..., 3]
    assert a[200, 200] == 255 and a[10, 10] == 0


def test_dark_bg_cutout_ignores_light_backgrounds(white_canvas, to_img):
    assert dark_bg_cutout(to_img(white_canvas()), fill_bg_holes=True) is None


def test_upscale_small_cutout(to_img):
    rgba = np.zeros((300, 300, 4), np.uint8)
    rgba[50:250, 100:200] = (200, 100, 50, 255)
    out = upscale_cutout(to_img(rgba))
    assert out.size == (600, 600)  # capped at 2x
