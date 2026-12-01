# AGENTS.md

Instructions for any AI coding agent (Claude Code, Codex, Cursor, Copilot, Gemini CLI, Aider…) working in this repo. Human docs: [README.md](README.md) (pipeline + usage) and [docs/INPUT_GUIDE.md](docs/INPUT_GUIDE.md) (how to make input images).

## What this project is

`wam3dgen` turns one 2D image (usually generated with Gemini) into a Unity-ready 3D asset. It's a Python CLI that runs TripoSR, then drives a headless Blender. The target is Unity import (FBX/GLB, metres, Y-up, origin at the feet).

## Hard constraints

- **Hardware:** RTX 3050 Laptop, **4 GB VRAM**, ~8 GB RAM, Windows 11. Don't propose or switch to models that need more (Hunyuan3D, TRELLIS, InstantMesh…) as local defaults. Keep TripoSR's bake at ≤1024 px; higher resolutions run out of GPU memory.
- **Licences:** everything shipped must be free for commercial use (TripoSR is MIT).
- **Python 3.11 only** (`>=3.11,<3.12`), managed with `uv`. Run things with `uv run …`, never a bare `pip install`.
- **Blender** is 5.3, launched as a subprocess (`blender -b --factory-startup --python blender_unity.py -- job.json`). `blender_unity.py` runs *inside* Blender: it can only import `bpy`/`bmesh`/`mathutils` and the standard library, never the project's own modules or numpy-only extras.
- Docs live as Markdown files in the repo (`README.md`, `docs/`), not in external doc tools.

## Commands

```powershell
uv sync --python 3.11                                          # install
uv run wam3dgen "input\dark pendukz.jpg" --height 1.8 --preview  # full pipeline, one image
uv run wam3dgen input --height 1.8                             # every image in a folder
uv run wam3dgen-view                                           # browser viewer on :8765
```

There is no unit-test suite. **To verify a change, run the pipeline on a real input with `--preview` and look at the four `output/<name>/<name>_preview_*.png` renders** (front, threequarter, side, back). Also check the log lines that start with `[wam3dgen`. `input/` and `output/` are git-ignored.

## Pipeline (where to change what)

| # | Stage | File | Notes |
| --- | --- | --- | --- |
| 1 | Cut out (rembg, recentre to 85%) | `generate.py` `Generator.cutout` | Keeps full resolution |
| 2 | TripoSR shape, marching cubes | `generate.py` `Generator.run` | `--mc-resolution`, `--chunk-size` for memory |
| 3 | TripoSR base colour → UV atlas | `third_party/TripoSR/tsr/bake_texture.py` | Blurry; capped at 1024 px |
| 4 | Project the sharp source image onto the texture | `project.py` `project_texture` | See invariants below |
| 5 | Weld, drop fragments, smooth | `blender_unity.py` `cleanup`, `smooth` | |
| 6 | Decimate + fresh UV unwrap | `blender_unity.py` `decimate`, `unwrap` | Unwraps a relaxed copy, then copies the UVs back |
| 7 | Cycles bake high → low (albedo + tangent normal) | `blender_unity.py` `bake_maps` | Only when decimation happened |
| 8 | Scale, material, export, previews | `blender_unity.py` `normalize`, `make_material`, `export`, `render_preview` | Roughness 1, specular 0 |
| 9 | Batch loop, flags, Unity copy | `cli.py` | `job.json` is the contract between `cli.py` and Blender |

## Invariants: don't break these

- **TripoSR camera** (used by `project.py`): it sits at `(1.9·cos az, 1.9·sin az, 0)` in raw mesh coordinates, looks at the origin, Z is up, vertical FOV is 40°, and azimuth 0 is the input view. Image columns increase towards world +Y. This was verified on real data (97% of vertices land inside the silhouette, and the left/right flip was confirmed with the asymmetric gem colours). Any change here must be re-verified the same way.
- `project.py` works in **raw TripoSR coordinates** (`work/<name>_raw.obj`), *before* Blender reorients anything (`--front +x` → Unity +Z).
- UV rows: the GL framebuffer row 0 is the bottom (`v=0`), so arrays are flipped with `[::-1]` to match image rows. The TripoSR texture is saved with `FLIP_TOP_BOTTOM` for the same reason.
- The FBX references textures by file name only (`path_mode="STRIP"`), so textures must sit next to the FBX in `output/<name>/`.
- Images ending in `_back` are back views, never assets of their own (`cli.expand_inputs`).
- Lighting is baked into the colours, so the exported material stays matte.

## Conventions

- Keep the CLI flags, the README flag table and this file in sync when you add or change a stage.
- Log through `_log` (Python side) / `log` (Blender side) with the `[wam3dgen…]` prefix; `cli.run_blender` only echoes those lines.
- Scripts that run in Blender: look shader nodes up by **type**, not by name (names are localised), e.g. `next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")`.
- Don't commit generated assets, model weights or the user's input images.

## Known limits / next steps

- Single-view geometry: hair and capes that are thin or flow away from the body come out as blobs. The fix is better input (see INPUT_GUIDE), not code.
- Sides that neither the front nor the back camera sees use TripoSR's colour-matched blur.
- No rigging yet. The A-pose output is ready for Mixamo or Blender auto-rigging.
