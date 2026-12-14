# Architecture

How wam3dgen is put together, and the exact contracts between its stages. Read this before changing how stages talk to each other. For *where to change what* inside a stage, see the pipeline table in [AGENTS.md](../AGENTS.md).

## Big picture

wam3dgen is a Python package that orchestrates three runtimes:

```
 host Python (uv, Python 3.11)            Blender 5.3 (headless subprocess)         Unity 6 (editor / batch)
 ─────────────────────────────            ─────────────────────────────────         ────────────────────────
 cli.py ─ generate.py ─ project.py   ──►  blender_scripts/export_unity.py      ──►  Assets/Editor/Wam3dgenImporter.cs
   │        │                         job.json        (clean, bake, export)  FBX    (import settings, Animator)
   │        └─ preprocess.py                                                         Assets/Scripts/CharacterPlayground.cs
   │                                                                                 (playground movement, gaits)
 rig.py ─────────────────────────────►  blender_scripts/rig_animate.py
   │   └─ pose_detect.py (own uv env)   job.json   + wam_bl/* (joints, skeleton,
   │                                               mesh2motion, procedural, render,
 unity_sync.py ──────────────────────────────────  rig_export)  ──► FBX + <name>_rig.json ──►  (same importer)
 unity_batch.py ── tests/run_unity_rig_test.py, tools/make_unity_screenshots.py (throwaway Unity projects)
```

Each runtime boundary is a **file contract** (`job.json`, `<name>_result.json`, `<name>_rig.json`, the files in `output/<name>/`), never shared memory or imports. That's what keeps the Blender scripts free of host dependencies and the Unity side free of Python.

## Package layout

| Module | Runs in | Responsibility |
| --- | --- | --- |
| `paths.py` | host | Every repo path (third-party dirs, Blender scripts, playground, docs). Single source of truth |
| `log.py` | host | `log()` / `warn()` with the `[wam3dgen]` prefix |
| `inputs.py` | host | Input discovery (`expand_inputs`, extra views `_back` / `_side`, `safe_name`) |
| `preprocess.py` | host | Pure image ops before TripoSR: sheet split, dark-background matte, mask clean-up, upscale. Unit-tested |
| `generate.py` | host (GPU) | `Generator`: TripoSR load, inference, marching cubes, base bake, calls `project` |
| `project.py` | host | Paints source view(s) onto the UV texture using TripoSR's fixed camera (numpy + moderngl) |
| `blender.py` | host | `find_blender()`, `run_script()`: the one way to run Blender |
| `cli.py` | host | `wam3dgen` command: per-image loop, `job.json` for the export stage, optional Unity copy |
| `rig.py` | host | `wam3dgen-rig`: front render → MediaPipe → rig pass; preview contact sheet |
| `pose_detect.py` | **own uv env** | Standalone MediaPipe Pose script (must not import the package; MediaPipe pins an old protobuf) |
| `unity_sync.py` | host | `wam3dgen-sync` and `copy_to_unity()` |
| `unity_batch.py` | host | Find Unity, build a throwaway project, run a static C# method in batch mode |
| `viewer.py` / `viewer.html` | host | `wam3dgen-view` browser viewer |
| `showcase.py` | host | `wam3dgen-showcase` README comparison strips |
| `blender_scripts/export_unity.py` | **Blender** | Stage 2: weld, smooth, decimate, unwrap, Cycles bake (GPU if available), scale, material, export, previews |
| `blender_scripts/rig_animate.py` | **Blender** | Rig entry point (modes below) |
| `blender_scripts/wam_bl/common.py` | Blender | `log`, `load_job`, `mesh_vertices`, `new_action`, `FPS` |
| `blender_scripts/wam_bl/joints.py` | Blender | Joint estimation from mesh shape, MediaPipe keypoint overrides, pixel → world |
| `blender_scripts/wam_bl/skeleton.py` | Blender | Skeleton build (Mesh2Motion names or procedural layout), skinning |
| `blender_scripts/wam_bl/mesh2motion.py` | Blender | Clip import, frame-by-frame retarget, no-slide gait speeds |
| `blender_scripts/wam_bl/procedural.py` | Blender | Fallback built-in clips (`--anim procedural`) |
| `blender_scripts/wam_bl/render.py` | Blender | Debug renders and the pixel-exact front render |
| `blender_scripts/wam_bl/rig_export.py` | Blender | Rigged FBX (turned 180° for Unity) / GLB / .blend |

**Import rules**

- Host modules import each other freely, but never `bpy`.
- `blender_scripts/*` import `bpy`, the standard library, numpy and `wam_bl`, never `wam3dgen.*`.
- Entry scripts add their own folder to `sys.path` so `wam_bl` resolves inside Blender.
- `pose_detect.py` imports only mediapipe, numpy and Pillow.

## Data flow for one image

```
input/ranger.png (+ ranger_back.png, ranger_side.png)
  │ inputs.expand_inputs / find_view
  ▼
generate.Generator.run
  │ preprocess.split_turnaround → dark_bg_cutout | rembg + clean_alpha → upscale_cutout → resize_foreground
  │ TripoSR → marching cubes → tsr.bake_texture (1024 px)
  │ project.project_texture (front 0°, back 180°, sides ±90°)
  ▼
output/ranger/work/ranger_raw.obj + ranger_albedo.png           (TripoSR raw Z-up space)
  │ blender.run_script(export_unity.py, job.json)
  ▼
output/ranger/ranger.fbx/.glb/.blend, _albedo.png, _normal.png, _preview_*.png, _result.json
  │ wam3dgen-rig: rig.run_rig
  │   1. rig_animate.py  mode=render_front → work/rig/ranger_front.png + front.json
  │   2. pose_detect.py  (uv --with mediapipe) → work/rig/keypoints.json
  │   3. rig_animate.py  (rig) → skeleton, skin, clips, speeds, debug frames
  ▼
ranger.fbx/.glb/.blend (rigged), ranger_rig.json, ranger_anim_preview.png
  │ wam3dgen-sync → unity-playground/Assets/wam3dgen/ranger/
  ▼
Wam3dgenImporter.cs → Generic rig, looping clips, ranger_Animator.controller
```

## File contracts

### `job.json` → `blender_scripts/export_unity.py`

| Key | Type | Meaning |
| --- | --- | --- |
| `obj` | path | Raw TripoSR mesh with UVs (`work/<name>_raw.obj`) |
| `texture` | path | Albedo on the raw UVs |
| `out_dir`, `name` | path, str | Where results go / asset name |
| `height` | float | Metres |
| `max_faces` | int | Decimation target (0 = keep all) |
| `formats` | list | `fbx`, `glb`, `obj` |
| `preview` | bool | Render four preview PNGs |
| `front_axis` | str | `+x` / `-x` / `+y` / `-y`: raw axis the object faces |
| `smooth`, `rebake`, `texture_size` | int, bool, int | Clean-up and bake options |
| `sculpt`, `micro` | float, float | Bump-layer strengths baked into the normal map (0 = off; needs `rebake`) |

Writes `<name>_result.json`: `{"fbx": path, "glb": path, "blend": path, "preview": [paths]}`.

### `job.json` → `blender_scripts/rig_animate.py`

| `mode` | Keys | Does |
| --- | --- | --- |
| `render_front` | `blend`, `name`, `front_png`, `front_json` | Level orthographic front render; `front.json` = `{H, ortho_scale, res, cx, cz}` for exact pixel → world |
| `export_fbx` | `blend`, `out_dir`, `name` | Re-export an already-rigged `.blend` (quick fixes, experiments) |
| *(none)* | `blend`, `out_dir`, `name`, `formats`, `debug_dir`, `front_json`, `keypoints` (or null), `anim` (`mesh2motion` / `procedural`), `m2m_dir`, `run_clip`, `cape` (bool) | Full rig + clips + export |

### `keypoints.json` (from `pose_detect.py`)

`{"joints": {"shoulder.L": [x_px, y_px, visibility], ...}, "size": [w, h]}`. `.L` = the character's left = world +X.

### `<name>_rig.json` (written by the rig, read by Unity and tests)

```json
{
  "rig": "wam3dgen-m2m-human-v1",
  "anim_source": "mesh2motion",
  "fps": 24,
  "height": 1.8,
  "walk_speed_per_height": 0.38,
  "run_speed_per_height": 2.44,
  "sprint_speed_per_height": 3.69,
  "clips": [{"name": "Run", "frames": 28, "seconds": 1.17, "loop": true}],
  "bones": ["root", "pelvis"],
  "files": {"fbx": "...", "glb": "...", "blend": "..."},
  "debug": ["...png"]
}
```

The Unity importer treats the presence of this file next to the FBX as "rigged", takes **loop flags** from `clips`, and copies the speeds into Animator parameters (`WalkSpeedPerHeight`, `RunSpeedPerHeight`, `SprintSpeedPerHeight`). Speeds × character height = no-slide m/s.

## Coordinate conventions

| Space | Up | Character faces | Where |
| --- | --- | --- | --- |
| TripoSR raw | +Z | +X (camera at +X) | `work/<name>_raw.obj`, `project.py` |
| Blender (after export) | +Z | −Y | `.blend`, rig scripts. `.L` bones at +X |
| Unity | +Y | +Z | Imported FBX. The rigged FBX is turned 180° at export to achieve this |

## Performance (RTX 3050 Laptop, 4 GB)

| Stage | Typical | Notes |
| --- | --- | --- |
| TripoSR model load | 15–55 s | Once per `wam3dgen` invocation; batch many images in one call |
| Inference + marching cubes | 10–30 s | GPU + CPU |
| TripoSR base bake | ~20 s | 1024 px max (4 GB limit) |
| Projection | ~5 s | numpy + moderngl |
| Blender export stage | ~15 s | Cycles bake on OptiX/CUDA (~11 s); ~45 s on CPU |
| Rig (per character) | ~20 s | Includes MediaPipe (cached env) and debug renders |

The Blender log prints per-stage timings, so check them before optimizing.
