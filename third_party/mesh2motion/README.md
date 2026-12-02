# Mesh2Motion assets (vendored)

From [Mesh2Motion](https://github.com/Mesh2Motion/mesh2motion-app) by Scott Petrovic and contributors,
commit in [`COMMIT`](COMMIT), path `static/assets/human/`. Mesh2Motion's art assets (rigs,
skeletons, animations) are **CC0 1.0** (public domain; see [LICENSE-CC0.md](LICENSE-CC0.md)),
so they can ship inside this MIT project and in commercial games.

| File | Used as |
| --- | --- |
| `human/skeleton.glb` | Reference skeleton (bone names / hierarchy) |
| `human/rest-pose.glb` | Rest pose reference |
| `human/jog.glb` | **Run** clip (default movement) |
| `human/sprint.glb` | **Sprint** clip |
| `human/walk.glb` | **Walk** clip |
| `human/idle-a.glb` | **Idle** clip |
| `human/sword-attack.glb` | **Attack** clip |

`wam3dgen-rig` builds a skeleton with Mesh2Motion's bone names on each character and
retargets these clips onto it (`src/wam3dgen/rig_animate.py`, `retarget_clip`).

To use a different clip from Mesh2Motion's library (~200 human clips: `jog`, `walk-relaxed`,
`zombie-walk`, `punch-jab`, …), download it from the same folder at the same commit, e.g.

    https://raw.githubusercontent.com/Mesh2Motion/mesh2motion-app/<COMMIT>/static/assets/human/animations/jog.glb

and change the file name in `build_m2m_clips`.
