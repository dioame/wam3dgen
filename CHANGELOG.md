# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-02

### Added

- `wam3dgen-rig`: automatic rigging for humanoids. Joints come from MediaPipe Pose on a pixel-exact front render (shape-based fallback), on a skeleton with Mesh2Motion bone names and automatic skin weights.
- Mesh2Motion (CC0) **Run / Sprint / Walk / Idle / Attack** clips, retargeted frame by frame. No-slide gait speeds are measured on the source skeleton and scaled by leg length.
- Unity playground: Generic-rig import, a Locomotion blend tree (walk / run / sprint), WASD / Shift / Ctrl / Space controls, controllers rebuilt in place, auto-assigned on Play.
- Real-Unity test (`tests/run_unity_rig_test.py`) and unit tests (`uv run pytest`).
- README Unity images and their generator (`tools/make_unity_screenshots.py`).
- Developer docs: CONTRIBUTING.md, docs/ARCHITECTURE.md; CI (lint, format, unit tests).

### Changed

- Reorganised the package:
  - shared `paths`, `log`, `blender`, `inputs`, `unity_batch` modules,
  - pure image preprocessing split into `preprocess.py`,
  - Blender scripts moved to `blender_scripts/` (`export_unity.py`, `rig_animate.py` + the `wam_bl` library).
- The Blender export stage logs per-stage timings.

### Performance

- The Cycles bake runs on the GPU (OptiX, then CUDA, CPU fallback). The Blender export stage went from ~43 s to ~15 s on an RTX 3050 Laptop.

### Fixed

- Rigged characters faced backwards in Unity (FBX turned 180° at export).
- Run / Sprint clips imported without looping ("skating" after one cycle); loop flags now come from `<name>_rig.json`.
- Character pivot off the body when bags or tails widened the bounding box (pivot moved to the pelvis).

## [0.1.0] - 2026-12-02

### Added

- Image → 3D pipeline: rembg cut-out, TripoSR, projection of the sharp source image(s), Blender clean-up, re-unwrap, albedo + normal bake, FBX/GLB export for Unity.
- Turnaround-sheet splitting, back/side view projection, dark-background matting, mask clean-up.
- Browser viewer, README showcase images, Unity sync, MIT licence.
