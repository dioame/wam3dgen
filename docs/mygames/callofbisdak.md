Build a game-ready 3D character in Blender for a Unity URP isometric game.
It must use a RIGID-SEGMENT rig (no armature, no skin weights).

CHARACTER
- Name / title: [NAME] — [TITLE]
- Concept: [one paragraph: who they are, armour/clothing, weapon]
- Palette: [3–5 colours]   Signature motif: [one repeated design element]
- Original design. Realistic human proportions, a strong silhouette that reads from a
  small top-down isometric camera (30° pitch, 45° yaw).

POSE & SCALE (critical)
- Meters, Z up. Feet flat on Z=0, character faces -Y (Blender front view).
- Total height about 1.60–1.65 m (helmet/hair may reach about 1.75).
- REST POSE: standing straight, torso upright, legs straight and slightly apart,
  ARMS STRAIGHT DOWN at the sides (NOT a T-pose or A-pose), palms facing the thighs,
  right hand in a loose closed fist (it will hold a weapon), left hand relaxed or a fist.

JOINT EMPTIES (create Empties with EXACTLY these names, zero rotation, scale 1)
  <Root empty named [NAME]> at (0,0,0)
    Hip_L      at height 0.88, 0.10 m to the character's LEFT
      Knee_L   at height 0.48 (directly below Hip_L)
    Hip_R      at height 0.88, 0.10 m to the character's RIGHT
      Knee_R   at height 0.48
    Spine      at height 0.90, centered
      Shoulder_L  at height 1.37, 0.20 m left
        Elbow_L   at height 1.08 (directly below Shoulder_L)
      Shoulder_R  at height 1.37, 0.20 m right
        Elbow_R   at height 1.08
      Head        at height 1.43 (base of the neck)
Parent hierarchy must be exactly as indented. Keep the transforms when parenting.

SPLIT THE MESH INTO RIGID PARTS and parent each to its joint (keep transform):
- Hip_L/R   : thigh, thigh armour/tassets on that side
- Knee_L/R  : shin, knee cop, boot
- Spine     : pelvis/belt, torso, chest armour, neck, skirt/coat front & back, cape anchor,
              backpack/quiver/scabbards
- Shoulder_L/R : upper arm, pauldron
- Elbow_L/R : forearm, bracer/gauntlet, HAND, any held shield or weapon
- Head      : head, face, hair, helmet, plume
Every joint rotates independently (legs swing ±60°, knees bend up to 90°, elbows up to 120°,
spine twists ±40°). Hide the seams: put overlapping cuffs, sleeves, couters, knee cops, a gorget/collar
and a belt line at each joint so no gap or clipping shows when a part rotates.
Each part's object origin can stay anywhere; only the parent empty matters.
No hand/finger/wrist bones: hands are rigid and sculpted in their final grip.
Grip point of the right fist: 0.28 m below Elbow_R, 0.02 m forward.

OPTIONAL ANIMATED EXTRAS (use these exact names if you want them):
- Cape: a separate mesh under Spine named "Cloak", grid-like topology (about 20×12 quads),
  hanging from the shoulders (it will get cloth physics in Unity).
- Hair locks / scarf tails: Wing_L / Wing_R under Spine (these sway).
- Floating ornaments: RuneOrbitRoot (children orbit around the body at about 0.78 m).

MESH & MATERIALS
- 15k–40k triangles total, clean normals, applied scale/rotation on mesh parts
  (Ctrl+A → Rotation & Scale on meshes only; NOT on the joint empties' positions).
- PBR materials (Principled BSDF): Base Color, Normal, Metallic, Roughness.
  Bake textures to 1024 or 2048 px PNGs. Materials must read as what they are
  (steel, mail, leather, cloth, wood, skin). Little or no emission.
- Name every object, mesh and material with the prefix "[NAME]_".
- No colliders, no armature, no shape keys, no modifiers left unapplied.

EXPORT
- FBX: Selected/visible objects, Object Types = Empty + Mesh,
  Apply Scalefactors = "FBX All", Forward = -Z Forward, Up = Y Up, Apply Transform ON,
  Add Leaf Bones OFF, Bake Animation OFF. Export textures alongside it (Path Mode = Copy, embed off).
- File: [NAME].fbx

VERIFY BEFORE EXPORT
- Rotate Hip_L 60° forward, Knee_L 90°, Shoulder_R 90° forward, Elbow_R 110°, Spine 40° twist:
  nothing detaches, no big gaps, no obvious clipping. Reset everything to 0 afterwards.
- Renders: front, back, 3/4, and a top-down 30°/45° shot at small size to check the silhouette.