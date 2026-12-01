"""Stage 1b: paint the sharp source image(s) onto the mesh texture.

TripoSR's own colours come from a low-resolution triplane, so fine detail
(faces, tattoos, patterns) is lost. But TripoSR always "sees" the input from a
fixed camera (azimuth 0, distance 1.9, vertical FOV 40 degrees, looking at the
origin, Z up), so we know exactly where every input pixel lands on the mesh.

For every texel of the UV atlas we:
  1. look up its 3D position and normal (rasterised in UV space),
  2. project it into the front camera (and an optional back camera),
  3. keep it only if it is visible (depth test) and faces that camera,
  4. blend the sharp image colour over TripoSR's colour by that weight.

TripoSR's colour is kept for surfaces no camera sees (sides, under arms) and is
colour-matched to the source so the transition is not visible.

All maths is in TripoSR's raw coordinates (the space of `<name>_raw.obj`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

CAM_DISTANCE = 1.9
CAM_FOVY_DEG = 40.0
DEPTH_RES = 1024


@dataclass
class View:
    rgba: np.ndarray        # H x W x 4 float [0,1], straight alpha
    azimuth_deg: float      # 0 = front (TripoSR input camera), 180 = back
    fit_bbox: bool          # rescale the image so its silhouette matches the mesh


def _camera(azimuth_deg: float):
    a = math.radians(azimuth_deg)
    pos = np.array([CAM_DISTANCE * math.cos(a), CAM_DISTANCE * math.sin(a), 0.0])
    fwd = -pos / np.linalg.norm(pos)
    up = np.array([0.0, 0.0, 1.0])
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    return pos, right, up, fwd


def _load_obj(path: Path):
    import trimesh

    m = trimesh.load(str(path), process=False, force="mesh")
    V = np.asarray(m.vertices, dtype=np.float64)
    F = np.asarray(m.faces, dtype=np.int64)
    UV = np.asarray(m.visual.uv, dtype=np.float64)
    # xatlas splits vertices along UV seams; compute normals on the welded
    # mesh so seams don't show up as lighting/weight discontinuities.
    _, inv = np.unique(np.round(V, 6), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])  # area-weighted
    acc = np.zeros((inv.max() + 1, 3))
    for k in range(3):
        np.add.at(acc, inv[F[:, k]], fn)
    N = acc[inv]
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
    return V, F, UV, N


def _rasterize_uv(ctx, V, F, UV, N, res):
    """Per-texel 3D position and normal. Returns pos (res,res,3), nrm, mask."""
    import moderngl

    prog = ctx.program(
        vertex_shader="""
            #version 330
            in vec2 in_uv; in vec3 in_pos; in vec3 in_nrm;
            out vec3 v_pos; out vec3 v_nrm;
            void main() {
                v_pos = in_pos; v_nrm = in_nrm;
                gl_Position = vec4(in_uv * 2.0 - 1.0, 0.0, 1.0);
            }""",
        fragment_shader="""
            #version 330
            in vec3 v_pos; in vec3 v_nrm;
            layout(location=0) out vec4 o_pos;
            layout(location=1) out vec4 o_nrm;
            void main() { o_pos = vec4(v_pos, 1.0); o_nrm = vec4(v_nrm, 1.0); }""",
    )
    vao = ctx.vertex_array(prog, [
        (ctx.buffer(UV.astype("f4").tobytes()), "2f", "in_uv"),
        (ctx.buffer(V.astype("f4").tobytes()), "3f", "in_pos"),
        (ctx.buffer(N.astype("f4").tobytes()), "3f", "in_nrm"),
    ], ctx.buffer(F.astype("i4").tobytes()))
    tp = ctx.texture((res, res), 4, dtype="f4")
    tn = ctx.texture((res, res), 4, dtype="f4")
    fbo = ctx.framebuffer(color_attachments=[tp, tn])
    fbo.use()
    fbo.clear(0, 0, 0, 0)
    ctx.disable(moderngl.DEPTH_TEST)
    vao.render()
    pos = np.frombuffer(tp.read(), dtype="f4").reshape(res, res, 4)
    nrm = np.frombuffer(tn.read(), dtype="f4").reshape(res, res, 4)
    # GL row 0 is v=0 (bottom); image row 0 is the top of the texture.
    pos, nrm = pos[::-1], nrm[::-1]
    mask = pos[..., 3] > 0.5
    n = nrm[..., :3]
    n = n / (np.linalg.norm(n, axis=-1, keepdims=True) + 1e-12)
    return pos[..., :3].astype(np.float64), n, mask


def _depth_map(ctx, V, F, cam, res):
    """Distance along the view axis of the nearest surface per pixel (inf = empty)."""
    import moderngl

    c, right, up, fwd = cam
    fn = 1.0 / math.tan(math.radians(CAM_FOVY_DEG) / 2)
    prog = ctx.program(
        vertex_shader="""
            #version 330
            uniform vec3 c; uniform vec3 r; uniform vec3 u; uniform vec3 f; uniform float fn;
            in vec3 in_pos; out float v_z;
            void main() {
                vec3 d = in_pos - c;
                float z = dot(d, f);
                v_z = z;
                gl_Position = vec4(fn * dot(d, r), fn * dot(d, u), (z - 1.0) / 2.0 * z, z);
            }""",
        fragment_shader="""
            #version 330
            in float v_z; out vec4 o;
            void main() { o = vec4(v_z, 0.0, 0.0, 1.0); }""",
    )
    for k, val in (("c", c), ("r", right), ("u", up), ("f", fwd)):
        prog[k].value = tuple(float(x) for x in val)
    prog["fn"].value = fn
    vao = ctx.vertex_array(prog, [(ctx.buffer(V.astype("f4").tobytes()), "3f", "in_pos")],
                           ctx.buffer(F.astype("i4").tobytes()))
    tex = ctx.texture((res, res), 4, dtype="f4")
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=ctx.depth_renderbuffer((res, res)))
    fbo.use()
    fbo.clear(0, 0, 0, 0, depth=1.0)
    ctx.enable(moderngl.DEPTH_TEST)
    vao.render()
    ctx.disable(moderngl.DEPTH_TEST)
    out = np.frombuffer(tex.read(), dtype="f4").reshape(res, res, 4)[::-1]
    depth = np.where(out[..., 3] > 0.5, out[..., 0], np.inf)
    return depth


def _project(P, cam):
    """World points -> (x_ndc, y_ndc, z) with y_ndc up, like the TripoSR camera."""
    c, right, up, fwd = cam
    fn = 1.0 / math.tan(math.radians(CAM_FOVY_DEG) / 2)
    d = P - c
    z = d @ fwd
    return fn * (d @ right) / z, fn * (d @ up) / z, z


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    return xs.min(), xs.max(), ys.min(), ys.max()


def _bilinear(img, x, y):
    """Sample img (H,W,C) at float pixel coords (x right, y down)."""
    H, W = img.shape[:2]
    x = np.clip(x, 0, W - 1.001)
    y = np.clip(y, 0, H - 1.001)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    a = img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx
    b = img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _view_weights(view: View, ctx, V, F, P, Nt, log):
    """Returns (colour (n,3), weight (n,)) for the texel points P with normals Nt."""
    from scipy.ndimage import binary_erosion

    cam = _camera(view.azimuth_deg)
    depth = _depth_map(ctx, V, F, cam, DEPTH_RES)
    xn, yn, z = _project(P, cam)
    # Depth-map pixel coords (nearest) for the visibility test.
    dx = np.clip(((xn + 1) / 2 * DEPTH_RES).astype(int), 0, DEPTH_RES - 1)
    dy = np.clip(((1 - yn) / 2 * DEPTH_RES).astype(int), 0, DEPTH_RES - 1)
    # Tolerance a little above one depth-map texel of slope; object is ~1 unit tall.
    visible = z <= depth[dy, dx] + 0.012

    to_cam = cam[0] - P
    to_cam /= np.linalg.norm(to_cam, axis=1, keepdims=True)
    facing = np.einsum("ij,ij->i", Nt, to_cam)
    w = _smoothstep(0.2, 0.6, facing) * visible

    img = view.rgba
    H, W = img.shape[:2]
    alpha = img[..., 3] > 0.5
    # Shave the cut-out edge so background fringe doesn't get painted on.
    core = binary_erosion(alpha, iterations=max(1, round(min(H, W) / 450)))
    if view.fit_bbox:
        # Map the image's silhouette box onto the mesh's silhouette box as seen
        # from this camera (the back image is drawn separately, so its framing
        # is not guaranteed to match TripoSR's).
        mx0, mx1, my0, my1 = _bbox(np.isfinite(depth))
        ix0, ix1, iy0, iy1 = _bbox(alpha)
        s = (iy1 - iy0) / max(1, (my1 - my0))  # uniform scale from heights
        mcx, mcy = (mx0 + mx1) / 2, (my0 + my1) / 2
        icx, icy = (ix0 + ix1) / 2, (iy0 + iy1) / 2
        px = icx + ((xn + 1) / 2 * DEPTH_RES - mcx) * s
        py = icy + ((1 - yn) / 2 * DEPTH_RES - mcy) * s
        log(f"back view fitted: scale {s * DEPTH_RES / H:.3f} of frame")
    else:
        px = (xn + 1) / 2 * W
        py = (1 - yn) / 2 * H
    px -= 0.5
    py -= 0.5
    inside = core[np.clip(py.round().astype(int), 0, H - 1), np.clip(px.round().astype(int), 0, W - 1)]
    w = w * inside
    col = _bilinear(img[..., :3], px, py)
    return col, w


def _color_match(src, ref, weight):
    """Affine per-channel transfer so `src` matches `ref` where weight is high."""
    sel = weight > 0.8
    if sel.sum() < 500:
        return src
    out = src.copy()
    for ch in range(3):
        ms, ss = src[sel, ch].mean(), src[sel, ch].std() + 1e-6
        mr, sr = ref[sel, ch].mean(), ref[sel, ch].std() + 1e-6
        k = np.clip(sr / ss, 0.7, 1.6)
        out[:, ch] = (src[:, ch] - ms) * k + mr
    return np.clip(out, 0, 1)


def _fill_empty(tex, mask):
    """Push edge colours into empty texels so mip-maps and seams don't bleed black."""
    from scipy.ndimage import distance_transform_edt

    _, (iy, ix) = distance_transform_edt(~mask, return_indices=True)
    return tex[iy, ix]


def _centerline_profile(mask: np.ndarray, n: int = 64) -> np.ndarray:
    _, _, y0, y1 = _bbox(mask)
    c = np.zeros(n)
    for k, t in enumerate(np.linspace(0.05, 0.98, n)):
        xs = np.where(mask[int(round(y0 + t * (y1 - y0)))])[0]
        c[k] = (xs.min() + xs.max()) / 2.0 if len(xs) else (c[k - 1] if k else 0.0)
    return (c - c.mean()) / (c.std() + 1e-6)


def _orient_side_right(side_rgba: np.ndarray, sil_m90: np.ndarray, log) -> np.ndarray:
    """Ensure the side view faces image-right (+X in the -90 deg camera)."""
    alpha = side_rgba[..., 3] > 0.5
    pm = _centerline_profile(sil_m90)
    pr = float(pm @ _centerline_profile(alpha))
    pl = float(pm @ _centerline_profile(alpha[:, ::-1]))
    if pl > pr:
        log("side view faces left -> flipped for -90 deg right-flank camera")
        return side_rgba[:, ::-1].copy()
    return side_rgba


def _side_body_alpha(alpha: np.ndarray) -> np.ndarray:
    """Drop a rear-sweeping tail (image-left of the legs) so row spans track the body."""
    from scipy.ndimage import label

    _, _, y0, y1 = _bbox(alpha)
    h = max(1, y1 - y0)
    torso_rows = [int(round(y0 + t * h)) for t in np.linspace(0.30, 0.48, 24)]
    backs, widths = [], []
    for r in torso_rows:
        xs = np.where(alpha[r])[0]
        if len(xs):
            backs.append(float(xs.min()))
            widths.append(float(xs.max() - xs.min()))
    if not backs:
        return alpha
    torso_back = float(np.median(backs))
    torso_w = max(8.0, float(np.median(widths)))

    out = alpha.copy()
    r_hip = int(round(y0 + 0.45 * h))
    min_x = int(round(torso_back - 0.12 * torso_w))
    keep_x = torso_back + 0.15 * torso_w
    for r in range(r_hip, y1 + 1):
        row = out[r]
        if not row.any():
            continue
        rlab, rn = label(row)
        if rn > 1:
            for cid in range(1, rn + 1):
                cxs = np.where(rlab == cid)[0]
                if cxs.max() < keep_x:
                    row[rlab == cid] = False
        if min_x > 0:
            row[:min_x] = False
    return out


def _side_weights(img_rgba: np.ndarray, body_alpha: np.ndarray, az_deg: float,
                  ctx, V, F, P, Nt):
    """Row-aligned flank projection for -90 deg (right) or +90 deg (left)."""
    from scipy.ndimage import binary_erosion, gaussian_filter1d

    cam = _camera(az_deg)
    depth = _depth_map(ctx, V, F, cam, DEPTH_RES)
    body_v = ~((V[:, 0] < -0.13) & (V[:, 2] < 0.05))
    depth_body = _depth_map(ctx, V, F[body_v[F].all(axis=1)], cam, DEPTH_RES)

    xn, yn, z = _project(P, cam)
    dx = np.clip(((xn + 1) / 2 * DEPTH_RES).astype(int), 0, DEPTH_RES - 1)
    dy = np.clip(((1 - yn) / 2 * DEPTH_RES).astype(int), 0, DEPTH_RES - 1)
    visible = z <= depth[dy, dx] + 0.012

    to_cam = cam[0] - P
    to_cam /= np.linalg.norm(to_cam, axis=1, keepdims=True)
    facing = np.einsum("ij,ij->i", Nt, to_cam)
    not_tail = ~((P[:, 0] < -0.13) & (P[:, 2] < 0.05))
    w = _smoothstep(0.15, 0.55, facing) * visible * not_tail

    H, W = img_rgba.shape[:2]
    core = binary_erosion(body_alpha, iterations=max(1, round(min(H, W) / 450)))

    sil_m = np.isfinite(depth_body)
    _, _, my0, my1 = _bbox(sil_m)
    _, _, iy0, iy1 = _bbox(body_alpha)

    n_bands = 256
    t_grid = np.linspace(0.0, 1.0, n_bands)
    m_lo, m_hi = np.zeros(n_bands), np.zeros(n_bands)
    i_lo, i_hi = np.zeros(n_bands), np.zeros(n_bands)
    for k, t in enumerate(t_grid):
        rm = int(np.clip(round(my0 + t * (my1 - my0)), 0, DEPTH_RES - 1))
        ri = int(np.clip(round(iy0 + t * (iy1 - iy0)), 0, H - 1))
        mxr = np.where(sil_m[rm])[0]
        ixr = np.where(body_alpha[ri])[0]
        m_lo[k], m_hi[k] = (mxr.min(), mxr.max()) if len(mxr) else (
            (m_lo[k - 1], m_hi[k - 1]) if k else (450, 600)
        )
        i_lo[k], i_hi[k] = (ixr.min(), ixr.max()) if len(ixr) else (
            (i_lo[k - 1], i_hi[k - 1]) if k else (W * 0.35, W * 0.65)
        )

    m_lo, m_hi = gaussian_filter1d(m_lo, sigma=10), gaussian_filter1d(m_hi, sigma=10)
    i_lo, i_hi = gaussian_filter1d(i_lo, sigma=10), gaussian_filter1d(i_hi, sigma=10)

    my_f = (1 - yn) / 2 * DEPTH_RES
    mx_f = (xn + 1) / 2 * DEPTH_RES
    t_pt = np.clip((my_f - my0) / max(1, my1 - my0), 0.0, 1.0)
    py = iy0 + t_pt * (iy1 - iy0) - 0.5

    mlo_p, mhi_p = np.interp(t_pt, t_grid, m_lo), np.interp(t_pt, t_grid, m_hi)
    ilo_p, ihi_p = np.interp(t_pt, t_grid, i_lo), np.interp(t_pt, t_grid, i_hi)
    u_span = (mx_f - mlo_p) / np.maximum(mhi_p - mlo_p, 8.0)
    px = ilo_p + u_span * (ihi_p - ilo_p) - 0.5

    inside = core[np.clip(py.round().astype(int), 0, H - 1), np.clip(px.round().astype(int), 0, W - 1)]
    inside &= (u_span >= -0.02) & (u_span <= 1.02)
    w = w * inside
    return _bilinear(img_rgba[..., :3], px, py), w


def project_texture(obj_path: Path, tripo_tex: Path, front: Image.Image,
                    back: Image.Image | None, out_path: Path, res: int,
                    side: Image.Image | None = None, log=print) -> Path:
    import moderngl

    V, F, UV, N = _load_obj(obj_path)
    ctx = moderngl.create_context(standalone=True)
    try:
        pos, nrm, mask = _rasterize_uv(ctx, V, F, UV, N, res)
        P, Nt = pos[mask], nrm[mask]

        tri_img = Image.open(tripo_tex).convert("RGB")
        if tri_img.size != (res, res):
            tri_img = tri_img.resize((res, res), Image.BICUBIC)
        tri = np.asarray(tri_img).astype(np.float64)[mask] / 255.0

        views = [View(np.asarray(front.convert("RGBA")).astype(np.float64) / 255.0, 0.0, False)]
        if back is not None:
            views.append(View(np.asarray(back.convert("RGBA")).astype(np.float64) / 255.0, 180.0, True))

        cols, ws = [], []
        for v in views:
            c, w = _view_weights(v, ctx, V, F, P, Nt, log)
            cols.append(c)
            ws.append(w)
            log(f"view {v.azimuth_deg:.0f} deg: covers {(w > 0.5).mean() * 100:.0f}% of the surface")

        side_pair = None
        if side is not None:
            s_rgba = np.asarray(side.convert("RGBA")).astype(np.float64) / 255.0
            body_v = ~((V[:, 0] < -0.13) & (V[:, 2] < 0.05))
            sil_m90 = np.isfinite(_depth_map(ctx, V, F[body_v[F].all(axis=1)], _camera(-90.0), 512))
            s_r = _orient_side_right(s_rgba, sil_m90, log)
            b_r = _side_body_alpha(s_r[..., 3] > 0.5)
            c_sr, w_sr = _side_weights(s_r, b_r, -90.0, ctx, V, F, P, Nt)
            c_sl, w_sl = _side_weights(s_r[:, ::-1], b_r[:, ::-1], 90.0, ctx, V, F, P, Nt)
            side_pair = (c_sr, w_sr, c_sl, w_sl)
            log(f"views +-90 deg: cover {((w_sr + w_sl) > 0.5).mean() * 100:.0f}% of the surface")
    finally:
        ctx.release()

    W = np.stack(ws, 1)
    C = np.stack(cols, 1)
    wsum = W.sum(1)
    fb_col = (C * W[..., None]).sum(1) / np.maximum(wsum, 1e-6)[:, None]
    fb_alpha = np.clip(wsum, 0, 1)

    if side_pair is not None:
        c_sr, w_sr, c_sl, w_sl = side_pair
        w_side = w_sr + w_sl
        side_col = (c_sr * w_sr[:, None] + c_sl * w_sl[:, None]) / np.maximum(w_side, 1e-6)[:, None]
        side_alpha = np.clip(w_side, 0, 1) * (1.0 - fb_alpha)
        total_alpha = fb_alpha + side_alpha
        proj = (fb_col * fb_alpha[:, None] + side_col * side_alpha[:, None]) / np.maximum(total_alpha, 1e-6)[:, None]
    else:
        total_alpha = fb_alpha
        proj = fb_col

    # TripoSR's colours are duller than the source; match them to the projected
    # colours on the front so unseen areas blend in.
    tri = _color_match(tri, fb_col, ws[0])
    a = np.clip(total_alpha, 0, 1)[:, None]
    final = proj * a + tri * (1 - a)

    tex = np.zeros((res, res, 3))
    tex[mask] = final
    tex = _fill_empty(tex, mask)
    Image.fromarray((np.clip(tex, 0, 1) * 255 + 0.5).astype(np.uint8)).save(out_path)
    return out_path
