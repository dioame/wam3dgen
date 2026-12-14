# wam3dgen — 2D Input Image Guide & Gemini Prompts

## How wam3dgen reads your image

wam3dgen builds the whole 3D model from **one single image**, so everything it knows about shape, depth and colour comes from that one picture. It uses TripoSR, a free single-view model that runs on the RTX 3050 (4 GB). The steps are:

1. **Background removal** (rembg) cuts the object out, then recentres it to fill about 85% of a square frame.
2. **TripoSR** guesses the full 3D shape, including the sides and back it cannot see.
3. **Texture** — TripoSR's own (blurry) colours are baked first, then the sharp input image is **projected** onto every surface it can see. An optional back-view image (`<name>_back.png`) is projected onto the back the same way.
4. **Blender cleanup** removes stray fragments, smooths the surface, reduces the mesh to 20,000 faces with a clean UV layout, bakes a 2048 px albedo and normal map from the detailed mesh, scales it to real size, puts the origin at the feet, and exports FBX/GLB for Unity.

What this means for the image:

- **What you show is what you get.** Visible surfaces get the image's own pixels, so they're as sharp as your art. Hidden ones (the back, under the arms, the soles) are guesses and come out blurrier, unless you also supply a back view (see below).
- **Lighting gets baked into the colours.** Shadows, highlights and glow in the image become permanent paint on the model, so the image should look like flat, evenly lit colour.
- **The silhouette drives the shape.** A clean, readable outline with gaps between parts (arms away from the body, legs apart) gives clean geometry. Overlapping parts fuse together.
- **One object per image.** Anything else in the frame (floor, props, a second character) gets fused into the mesh.

## Image requirements

Every image should meet all of these. The "Why" column is what goes wrong if it doesn't.

| Area | Requirement | Why |
| --- | --- | --- |
| Subject | Exactly one object or character, complete, nothing cropped (head, feet, weapon tips all inside the frame) | Cropped parts come out cut off or melted |
| Framing | Centred, square 1:1, subject fills 70–90% of the frame | Matches how TripoSR was trained |
| Resolution | 1024×1024 ideal, at least 512×512, PNG preferred | Low resolution gives a blurry texture |
| Camera angle | Slight 3/4 view: rotated 20–30° from straight-on, camera at the subject's mid-height, looking slightly down (5–15°). See the next section for each asset type | Shows the front and one side, so depth is easier to guess |
| Lens / perspective | Long-lens look, almost orthographic, no fisheye or wide-angle distortion | Distortion warps the proportions |
| Background | Plain solid white or light grey, no gradient, no texture, no floor, no ground shadow | Clean cut-out, and no floor fused to the feet |
| Lighting | Soft, even, diffuse studio light from the front. No hard shadows, rim light, glow, bloom or coloured lights | Lighting gets baked into the texture permanently |
| Materials | Matte or satin surfaces. Avoid mirror chrome, glass, transparency, water, smoke, fire | These can't be turned into a solid mesh |
| Style | Looks like a 3D render or clay model, with full shading of form. Stylised and cartoon are fine | Flat 2D art with black outlines gives flat, warped geometry |
| Pose (characters) | Neutral A-pose: standing straight, arms 30–45° away from the body, legs slightly apart, hands open, facing camera | Separated limbs = clean geometry, and the model is ready to rig in Mixamo for Unity |
| Thin parts | Avoid thin loose hair strands, chains, ropes, wires, lace, fur fringes; make them chunky and solid | Thin parts disappear or turn into blobs |
| Clutter | No text, logos, UI, frames, watermarks, extra props, or a second view of the subject | Anything in the frame becomes part of the mesh |
| Effects | No motion blur, no depth-of-field blur, no grain, no particles | Blur makes soft, lumpy geometry |

wam3dgen can't produce a rig, separate parts, or metal/roughness maps. You get **one mesh with a colour texture and a normal map**. Characters are rigged afterwards (Mixamo is free), and materials are tuned in Unity.

## Camera angle by asset type

Use a front-leaning 3/4 view for most assets. For a character, a straight front view with a slight turn keeps it symmetrical.

| Asset type | Rotation from front | Camera height | Pose / setup | wam3dgen `--height` |
| --- | --- | --- | --- | --- |
| Humanoid character | 0–15° | Chest height, 5° down | A-pose, arms 30–45° out, feet shoulder-width apart, facing camera | 1.8 (adult) |
| Creature / animal (4 legs) | 30–45° | Shoulder height, 10° down | Standing, all four legs visible and separated, tail away from body | 0.5–2.0 |
| Hand prop (cup, potion, tool) | 25–35° | 15–25° above, looking down | Upright, standing on its base | 0.1–0.4 |
| Weapon (sword, axe, gun) | Side profile turned 20° | Level, 10° down | Upright, blade up, laid out flat in the view, not pointing at the camera | 0.8–1.2 |
| Furniture / crate / barrel | 30–45° | 20–30° above | Standing on its base, doors and lids closed | 0.5–1.0 |
| Vehicle | 35–45° (front 3/4) | 15–20° above | Wheels straight, doors closed | 1.5 (car) |
| Small building / house | 35–45° | 20–30° above | Whole building with roof visible, no terrain around it | 4–8 |
| Rock / tree / plant | 20–30° | 10–15° above | Single isolated piece, compact crown, no ground | 0.5–5 |

Avoid: pure top-down, pure side-on (except for weapons), looking up from below, and back views.

## Gemini prompts

Copy the master template, replace the `[BRACKETS]`, and generate the image with Gemini (or any image model). Keep the fixed technical lines word for word; they enforce the requirements above.

### Master template

```text
A single [SUBJECT: detailed description — shape, materials, colours, key features], shown as a complete 3D game asset reference image.

View: [ANGLE: e.g. three-quarter front view rotated 25 degrees to the left], camera at [HEIGHT: e.g. mid-height, looking slightly down about 10 degrees], long telephoto lens with almost no perspective distortion.
[POSE/SETUP line — see camera table, e.g. standing upright on its base / neutral A-pose with arms 40 degrees away from the body]

The entire object is fully visible and centred, filling about 80% of a square 1:1 frame, with small empty margins on all sides; nothing is cropped.
Plain solid pure white background, no floor, no ground plane, no cast shadow, no reflections, no gradient.
Soft, even, diffuse studio lighting from the front, like an overcast light box; no harsh shadows, no rim light, no glow, no bloom, no coloured lights.
Rendered as a clean 3D model in [STYLE: e.g. stylized hand-painted game art / semi-realistic PBR / soft clay toy] style, matte and satin materials, clear readable silhouette, solid chunky shapes, no thin loose strands or wires.
No text, no logos, no watermark, no UI, no border, no extra objects, no second view, no motion blur, no depth of field, sharp focus everywhere.
```

### Character (humanoid)

```text
A single stylized fantasy female ranger character, about 25 years old, wearing a forest-green hooded cloak with the hood down, brown leather chest armour with brass buckles, beige linen shirt, dark brown trousers and knee-high leather boots, a short quiver on her back, short tied-back auburn hair in a solid chunky shape, shown as a complete 3D game asset reference image.

View: front view turned 10 degrees to the left, camera at chest height looking slightly down about 5 degrees, long telephoto lens with almost no perspective distortion.
Neutral A-pose: standing straight, arms held 40 degrees away from the body, palms open facing the thighs, feet shoulder-width apart, looking straight at the camera with a neutral expression. Arms and legs clearly separated from the torso with visible gaps.

The entire character from head to boots is fully visible and centred, filling about 85% of a square 1:1 frame, nothing cropped.
Plain solid pure white background, no floor, no ground plane, no cast shadow, no reflections, no gradient.
Soft, even, diffuse studio lighting from the front; no harsh shadows, no rim light, no glow.
Rendered as a clean 3D model in stylized hand-painted game art style, matte materials, clear readable silhouette, solid chunky shapes, no loose hair strands, no capes flowing away from the body.
No text, no logos, no watermark, no weapons in hands, no extra objects, no second view, sharp focus everywhere.
```

### Hand prop

```text
A single round potion bottle made of glazed red ceramic (not glass) with a cork stopper, a wrapped leather cord around the neck and a small brass label plate, shown as a complete 3D game asset reference image.

View: three-quarter view rotated 30 degrees, camera 20 degrees above looking down, long telephoto lens with almost no perspective distortion.
Standing upright on its flat base.

[keep the fixed lines from the master template; STYLE = stylized hand-painted game art]
```

### Weapon

```text
A single one-handed medieval longsword with a straight double-edged steel blade in brushed satin finish (not mirror), a dark blue leather-wrapped grip, a gold cross-guard with simple engraved bands and a round gold pommel, shown as a complete 3D game asset reference image.

View: side profile of the sword turned 20 degrees towards the camera so the blade thickness is visible, camera level looking down 10 degrees, long telephoto lens.
The sword stands vertically, blade pointing up, pommel at the bottom, not pointing at the camera.

[keep the fixed lines from the master template; STYLE = semi-realistic game art]
```

### Creature

```text
A single small cartoon dragon about the size of a dog, round chunky body, short thick legs, small folded wings tight against the back, stubby tail, teal scales with a cream belly and small rounded orange horns, shown as a complete 3D game asset reference image.

View: three-quarter front view rotated 35 degrees, camera at shoulder height looking down 10 degrees, long telephoto lens.
Standing on all four legs, legs clearly separated, tail curving away from the body, mouth closed, eyes open.

[keep the fixed lines from the master template; STYLE = soft clay toy]
```

### Foxes, wolves and other four-legged animals

Furry four-legged animals are harder than a dragon: fur, long thin legs, pointed ears and a big bushy tail are exactly the parts TripoSR melts or fuses. Follow these rules on top of the requirements table:

| Part | Do | Avoid |
| --- | --- | --- |
| Fur | Sculpted fur in large, solid clumps, like a carved wooden or clay figure; colour markings painted on, not shown as strands | Fluffy strands, wispy cheek tufts, fur sticking out of the silhouette |
| Legs | All four legs visible, slightly thicker than real, standing square with a clear gap between front and back legs and between left and right | Mid-stride, legs crossing or hidden behind each other, paws tucked under |
| Tail | Thick and solid, held out and slightly up, curving away from the body so you can see background between tail and hind legs | Tail wrapped around the body, hanging down against the hind legs, pointing at the camera |
| Ears | Upright, thick at the base, rounded tips | Thin paper-like ears, folded back flat against the head |
| Head / mouth | Mouth closed, head level or slightly turned towards the camera, eyes open | Open snarling mouth (teeth and tongue melt), howling with the head thrown back |
| Body | Side of the body facing the camera with the head towards the front 3/4, so the full length of the body reads | Head-on view (body hidden behind the head), sitting or lying poses |
| Colour | Clear, large colour areas (orange body, white chest, black socks) | Fine fur patterns, pale grey animals on white (use light grey background or the black-background tip below) |

Suggested `--height` (top of the ears to the paws, standing):

| Animal | `--height` |
| --- | --- |
| Fox / fennec | 0.45–0.55 (fennec 0.3) |
| Wolf | 0.9–1.0 |
| Large dog / husky | 0.75–0.85 |
| Big cat (lion, tiger) | 1.1–1.3 |
| Deer / horse | 1.6–1.8 |

**Fox prompt:**

```text
A single stylized red fox, slim body with slightly thick sturdy legs, orange-red fur sculpted into large smooth solid clumps, white chest, white cheeks and white tail tip, black lower legs like socks, black-backed upright ears with rounded tips, amber eyes, big thick bushy tail made of a few large solid fur shapes, shown as a complete 3D game asset reference image.

View: three-quarter front view rotated 40 degrees so the side of the body is visible, head turned slightly towards the camera, camera at shoulder height looking down 10 degrees, long telephoto lens with almost no perspective distortion.
Standing still on all four legs placed square under the body, front legs and hind legs clearly separated with visible gaps between every leg, tail held out behind and slightly raised, curving away from the body with a clear gap above the hind legs, ears upright, mouth closed, eyes open.

[keep the fixed lines from the master template; STYLE = stylized hand-painted game art; add "no fluffy loose fur strands, no whiskers"]
```

**Wolf prompt:**

```text
A single stylized grey wolf, strong muscular body, sturdy legs, thick neck ruff, fur sculpted into large solid layered clumps, dark grey back and saddle, light grey sides, cream-white belly, chest, muzzle and inner legs, upright thick ears with rounded tips, yellow eyes, long thick tail held low and away from the body, shown as a complete 3D game asset reference image.

View: three-quarter front view rotated 40 degrees so the side of the body is visible, head level and turned slightly towards the camera, camera at shoulder height looking down 10 degrees, long telephoto lens with almost no perspective distortion.
Standing alert on all four legs placed square under the body, every leg clearly separated with visible gaps, tail curving away from the hind legs, mouth closed, no teeth showing, eyes open.

[keep the fixed lines from the master template; STYLE = semi-realistic game art, place the grey wolf on a light grey background instead of white; add "no fluffy loose fur strands, no whiskers"]
```

**Multi-tailed fox (kitsune) prompt:** several tails are the hardest case, because tails that touch fuse into one blob. Keep it to 3–4 tails, fan them out like a hand of cards, and supply a back view.

```text
A single stylized mythical four-tailed white fox spirit, slim body with sturdy legs, white fur sculpted into large smooth solid clumps, soft red markings on the face, ear tips and tail tips, gold eyes, four thick solid tails, shown as a complete 3D game asset reference image.

View: three-quarter front view rotated 40 degrees, camera at shoulder height looking down 10 degrees, long telephoto lens with almost no perspective distortion.
Standing on all four legs placed square under the body, every leg clearly separated with visible gaps. The four tails rise from the base of the spine and fan out upwards and backwards like an open hand of cards, each tail clearly separated from the others with background visible between them, none touching the body or the hind legs. Ears upright, mouth closed, eyes open.

[keep the fixed lines from the master template; STYLE = soft clay toy; use a light grey background for a white fox; no glow, no flames, no spirit fire]
```

Tips for animals:

- Always make a matching back view (`<name>_back.png`) and, for wolves and foxes, a side profile (`<name>_side.png`): the long flank is what TripoSR blurs most.
- Dark animals (black wolf, black fox): use a uniform near-black studio background; wam3dgen mattes it directly so dark legs and tails are not cut away.
- If legs come out fused, reply to Gemini: *"Same image, but spread the legs so there is a clear gap between every leg."* If the tail is fused to the body: *"Same image, but hold the tail out and up, away from the hind legs."*
- If thin ears or legs melt, rerun with `--mc-resolution 320 --smooth 1`.
- `wam3dgen-rig` and Mixamo rig humanoids only, so skip them for four-legged animals. Rig the static mesh in Blender (Rigify has a quadruped preset) or with a Unity quadruped rig asset, and import it in Unity with **Rig → Animation Type: Generic**.

### Vehicle / building

```text
A single small medieval timber-frame market stall with a red-and-white striped cloth roof, wooden counter and two stacked crates attached to it, shown as a complete 3D game asset reference image.

View: three-quarter front view rotated 40 degrees, camera 25 degrees above looking down, long telephoto lens with almost no perspective distortion.
The whole structure including the roof is visible, standing alone with no terrain, no people, no ground.

[keep the fixed lines from the master template; STYLE = stylized hand-painted game art]
```

Tips for Gemini:

- Generate 3–4 variations and pick the one with the cleanest silhouette and flattest lighting.
- If Gemini adds a floor shadow or a gradient background, reply: *"Same image, but on pure flat white with no shadow under it."*
- If the pose is wrong, reply: *"Keep everything identical but move the arms 40 degrees away from the body."*

## Converting existing 2D art or sprites

If you already have a drawing, sprite or concept sheet, don't feed it in directly. Upload it to Gemini with this edit prompt first, so it becomes a 3D-looking reference image:

```text
Redraw the character/object in the attached image as a single complete 3D game model render, keeping its exact design, proportions, colours, costume details and identity.

Change only the presentation:
- [ANGLE from the camera table, e.g. front view turned 10 degrees to the left], camera at mid-height looking slightly down, long telephoto lens with almost no perspective distortion.
- [POSE, e.g. neutral A-pose with arms 40 degrees away from the body and feet shoulder-width apart] (characters only).
- Fully shaded 3D volume with soft form shading; no black outlines, no flat cel shading, no line art, no hatching.
- Entire subject visible and centred, filling about 80% of a square 1:1 frame, nothing cropped.
- Plain solid pure white background, no floor, no cast shadow, no gradient.
- Soft, even, diffuse front studio lighting; no harsh shadows, no rim light, no glow.
- Matte materials, solid chunky shapes, no thin loose strands.
- Remove all text, speech bubbles, logos, UI, borders, extra poses and other objects.
```

If the source is a **multi-view sheet** (front/side/back), crop out only the front or 3/4 view before uploading, and add: *"Use the side and back views only as reference for the design."*

Pixel art: add *"Interpret the pixel art as a smooth, high-resolution 3D model; do not keep the pixel grid."*

## Before you feed it in, then run

Check the image against this list:

- [ ] One subject, fully in frame, nothing cropped
- [ ] Square, at least 1024×1024 if possible
- [ ] Plain white or light-grey background, no floor shadow
- [ ] Flat, even lighting, no strong highlights or dark shadows
- [ ] 3/4 or front view at mid-height, no extreme perspective
- [ ] Limbs and parts separated with visible gaps
- [ ] No text, logos, extra objects, blur or thin loose strands

Put the images in the `input` folder and run from the project folder:

```powershell
# one image, character 1.8 m tall, copied straight into a Unity project
uv run wam3dgen input\ranger.png --height 1.8 --preview --unity-project "C:\Path\To\MyUnityGame"

# a whole folder of props
uv run wam3dgen input --height 0.3
```

Output goes to `output\<name>\`: an FBX and a GLB (both in metres, Y-up, facing Unity +Z), the albedo texture PNG, a .blend file, and preview renders. With `--unity-project`, these are copied to `Assets\wam3dgen\<name>\`.

In Unity: select the FBX, open **Materials** in the Inspector and click **Extract Materials** if you want to edit the material. For characters, rig the FBX in Mixamo first, then set **Rig → Animation Type: Humanoid**.

Useful flags if the result isn't right:

| Problem | Fix |
| --- | --- |
| Model faces the wrong way in Unity | `--front -x`, `+y` or `-y` |
| Too blocky / thin horns or spikes melted | `--mc-resolution 320 --smooth 1 --max-faces 30000` |
| Blurry fine details on intricate armour | `--texture-size 4096` (CPU/GL only; TripoSR's GPU bake stays at 1024) |
| Mottled blur on the left/right flanks | Add `<name>_side.png` (or `--side PATH`) or feed a clean 3-view (`front \| side \| back`) sheet |
| Out of GPU memory | `--chunk-size 2048` |
| Background removal ate part of the object | Uniform near-black (`#000000`) studio backgrounds are matted directly; otherwise use pure white, pass `--keep-bg-holes`, or supply a transparent PNG with `--no-rembg` |

## Back & side views, and turnaround sheets (optional, recommended for characters)

Generate a second image of the same subject from directly behind and save it next to the front image as `<name>_back.png` (for example `ranger.png` + `ranger_back.png`). You can also add a side profile as `<name>_side.png` (or pass `--side`) to paint both `±90°` flanks, and 2-view (`front | back`) or 3-view (`front | side | back`) turnaround sheets on a clean uniform background are split and projected automatically (pass `--no-split` to disable). Attach the front image in Gemini and use:

```text
The exact same character as in the attached image, seen from directly behind (back view, rotated 180 degrees), identical outfit, colours, proportions and A-pose, same scale and framing, the entire character fully visible and centred filling about 85% of a square 1:1 frame.
Plain solid pure white background, no floor, no shadow. Soft, even, diffuse studio lighting; no rim light, no glow. Same rendering style. No text, no extra objects, sharp focus.
```

The front and back must match in pose and proportions. Small framing differences are fine, because wam3dgen rescales the back image to the model's silhouette.
