using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;

/// <summary>
/// Builds and populates Assets/Scenes/Playground.unity as a 40x40m isometric map
/// using the hand-painted dirt/moss ground texture and all characters under Assets/wam3dgen/.
/// </summary>
[InitializeOnLoad]
public static class Wam3dgenPlaygroundSetup
{
    private const string WamRoot = "Assets/wam3dgen";
    private const string ScenePath = "Assets/Scenes/Playground.unity";
    // Painted ground texture, used when present (seamless, ~3 m per repeat).
    private const string GroundCustomTexPath = "Assets/Textures/Ground_Stone.jpg";
    private const float GroundCustomRepeats = 13f;  // 40 m / ~3 m per repeat -> stones ~0.5-0.8 m
    // Fallback: procedurally generated plain tiles (1 m per tile).
    private const string GroundTexPath = "Assets/Textures/Ground_PlainTiles.png";
    private const string GroundMatPath = "Assets/Materials/Ground.mat";

    static Wam3dgenPlaygroundSetup()
    {
        EditorApplication.playModeStateChanged += state =>
        {
            if (state == PlayModeStateChange.ExitingEditMode)
            {
                SyncCharacters();
                AssignAnimators();
            }
        };
        EditorApplication.delayCall += () =>
        {
            if (Application.isBatchMode || EditorApplication.isPlayingOrWillChangePlaymode) return;
            // Idempotent: keeps Ground.mat pointing at the current ground texture.
            GetOrCreateGroundMaterial();
            var active = SceneManager.GetActiveScene();
            if (string.IsNullOrEmpty(active.path) && File.Exists(ScenePath))
            {
                EditorSceneManager.OpenScene(ScenePath, OpenSceneMode.Single);
            }
        };
    }

    /// <summary>
    /// Give every rigged character in the open scene its Animator controller.
    /// Runs automatically when entering Play mode, so re-rigged characters animate
    /// without rebuilding the scene.
    /// </summary>
    [MenuItem("wam3dgen/Assign Character Animators")]
    public static void AssignAnimators()
    {
        int assigned = 0;
        foreach (var pg in Object.FindObjectsByType<CharacterPlayground>(FindObjectsSortMode.None))
        {
            if (pg.characters == null) continue;
            foreach (var go in pg.characters)
            {
                if (go == null) continue;
                string path = PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(go);
                if (string.IsNullOrEmpty(path)) continue;
                var ctrl = Wam3dgenImporter.GetOrCreateAnimator(path);
                if (ctrl == null) continue;
                var animator = go.GetComponent<Animator>() ?? go.AddComponent<Animator>();
                if (animator.runtimeAnimatorController != ctrl)
                {
                    animator.runtimeAnimatorController = ctrl;
                    EditorUtility.SetDirty(go);
                }
                animator.applyRootMotion = false;
                animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
                assigned++;
            }
        }
        if (assigned > 0) Debug.Log($"[wam3dgen] Animators assigned to {assigned} rigged character(s).");
    }

    /// <summary>One wam3dgen character in the scene: prefab instance, matte material, Animator if rigged.</summary>
    public static GameObject SpawnCharacter(string fbxPath, Transform parent)
    {
        GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath);
        if (prefab == null) return null;

        var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
        instance.name = Path.GetFileNameWithoutExtension(fbxPath);
        instance.transform.SetParent(parent, false);
        instance.transform.localPosition = Vector3.zero;
        instance.transform.localRotation = Quaternion.identity;

        Material mat = Wam3dgenImporter.GetOrCreateMatteMaterial(fbxPath);
        if (mat != null)
        {
            foreach (var r in instance.GetComponentsInChildren<Renderer>(true)) r.sharedMaterial = mat;
        }

        // Rigged characters (wam3dgen-rig) get real Run/Sprint/Walk/Idle/Attack clips.
        var ctrl = Wam3dgenImporter.GetOrCreateAnimator(fbxPath);
        if (ctrl != null)
        {
            var animator = instance.GetComponent<Animator>() ?? instance.AddComponent<Animator>();
            animator.runtimeAnimatorController = ctrl;
            animator.applyRootMotion = false;
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
        }
        return instance;
    }

    /// <summary>
    /// Make the open playground scene match Assets/wam3dgen/: add characters that were synced
    /// after the scene was built, drop entries whose files were deleted. Runs automatically after
    /// a character imports and when entering Play mode, so new characters show up without
    /// "Rebuild Playground Scene".
    /// </summary>
    [MenuItem("wam3dgen/Sync Characters Into Scene")]
    public static void SyncCharacters()
    {
        if (!AssetDatabase.IsValidFolder(WamRoot)) return;
        var fbxPaths = AssetDatabase.FindAssets("t:Model", new[] { WamRoot })
            .Select(AssetDatabase.GUIDToAssetPath)
            .Where(p => p.EndsWith(".fbx", System.StringComparison.OrdinalIgnoreCase))
            .Distinct()
            .ToList();

        foreach (var pg in Object.FindObjectsByType<CharacterPlayground>(FindObjectsSortMode.None))
        {
            pg.characters ??= new List<GameObject>();
            int removed = pg.characters.RemoveAll(c => c == null);
            var present = new HashSet<string>(pg.characters
                .Select(c => PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(c))
                .Where(p => !string.IsNullOrEmpty(p)));

            Transform parent = pg.stageRoot;
            if (parent == null)
            {
                var root = GameObject.Find("Characters") ?? new GameObject("Characters");
                parent = pg.stageRoot = root.transform;
            }

            var added = new List<string>();
            foreach (var path in fbxPaths.Where(p => !present.Contains(p)))
            {
                var instance = SpawnCharacter(path, parent);
                if (instance == null) continue;
                pg.characters.Add(instance);
                added.Add(instance.name);
            }

            if (added.Count > 0 || removed > 0)
            {
                EditorUtility.SetDirty(pg);
                EditorSceneManager.MarkSceneDirty(pg.gameObject.scene);
                if (!EditorApplication.isPlayingOrWillChangePlaymode) pg.ApplyMode();
                Debug.Log($"[wam3dgen] Scene synced: added {added.Count} character(s)" +
                          (added.Count > 0 ? $" ({string.Join(", ", added)})" : "") +
                          (removed > 0 ? $", removed {removed} missing" : "") + ". Save the scene to keep it.");
            }
        }
    }

    [MenuItem("wam3dgen/Rebuild Playground Scene")]
    public static void BuildPlaygroundScene()
    {
        ReapplyMatteMaterials();

        Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

        // Outdoor daylight ambient matching callofbisdak
        RenderSettings.ambientMode = AmbientMode.Trilight;
        RenderSettings.ambientSkyColor = new Color(0.62f, 0.70f, 0.78f);
        RenderSettings.ambientEquatorColor = new Color(0.50f, 0.52f, 0.48f);
        RenderSettings.ambientGroundColor = new Color(0.26f, 0.32f, 0.22f);
        RenderSettings.ambientIntensity = 0.9f;

        // 40x40 m Isometric Ground Plane (matches callofbisdak: Plane scale 4x1x4)
        GameObject ground = GameObject.CreatePrimitive(PrimitiveType.Plane);
        ground.name = "Ground";
        ground.transform.position = Vector3.zero;
        ground.transform.rotation = Quaternion.identity;
        ground.transform.localScale = new Vector3(4f, 1f, 4f);
        var groundRenderer = ground.GetComponent<Renderer>();
        if (groundRenderer != null)
        {
            groundRenderer.sharedMaterial = GetOrCreateGroundMaterial();
        }

        // 3-point outdoor daylight studio rig
        GameObject lightsRoot = new GameObject("StudioLights");
        Light key = CreateLight("KeyLight", lightsRoot.transform, new Vector3(45f, -35f, 0f), 1.2f, new Color(1f, 0.97f, 0.91f), LightShadows.Soft);
        Light fill = CreateLight("FillLight", lightsRoot.transform, new Vector3(25f, 135f, 0f), 0.45f, new Color(0.85f, 0.92f, 1f), LightShadows.None);
        Light rim = CreateLight("RimLight", lightsRoot.transform, new Vector3(25f, -155f, 0f), 0.45f, new Color(1f, 0.95f, 0.88f), LightShadows.None);

        // True Isometric Orthographic Camera (matches callofbisdak: pitch 30°, yaw 45°, ortho size 6)
        GameObject camGo = new GameObject("Main Camera");
        camGo.tag = "MainCamera";
        Camera cam = camGo.AddComponent<Camera>();
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = new Color(0.18f, 0.22f, 0.16f);
        cam.orthographic = true;
        cam.orthographicSize = 6f;
        cam.nearClipPlane = -50f;
        cam.farClipPlane = 100f;
        camGo.AddComponent<AudioListener>();
        camGo.transform.rotation = Quaternion.Euler(30f, 45f, 0f);
        camGo.transform.position = camGo.transform.rotation * (Vector3.back * 20f);

        // Character Stage
        GameObject stageRoot = new GameObject("Characters");
        var spawned = new List<GameObject>();

        if (AssetDatabase.IsValidFolder(WamRoot))
        {
            string[] guids = AssetDatabase.FindAssets("t:Model", new[] { WamRoot });
            var seen = new HashSet<string>();
            foreach (string guid in guids)
            {
                string path = AssetDatabase.GUIDToAssetPath(guid);
                if (!path.EndsWith(".fbx", System.StringComparison.OrdinalIgnoreCase)) continue;
                if (!seen.Add(path)) continue;

                GameObject instance = SpawnCharacter(path, stageRoot.transform);
                if (instance == null) continue;

                spawned.Add(instance);
            }
        }

        // Playground Controller
        GameObject controllerGo = new GameObject("PlaygroundController");
        CharacterPlayground playground = controllerGo.AddComponent<CharacterPlayground>();
        playground.characters = spawned;
        playground.stageRoot = stageRoot.transform;
        playground.orbitCamera = cam;
        playground.mapHalfSize = 20f;
        playground.isometricMode = true;
        playground.isoOrthoSize = 6f;
        playground.keyLight = key;
        playground.fillLight = fill;
        playground.rimLight = rim;

        // Lay out characters in lineup for immediate isometric inspection
        playground.lineupMode = true;
        playground.ApplyMode();

        Directory.CreateDirectory(Path.GetDirectoryName(ScenePath)!);
        EditorSceneManager.SaveScene(scene, ScenePath);
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        Debug.Log($"[wam3dgen] Built isometric {ScenePath} (40x40m) with {spawned.Count} character(s).");
    }

    public static void BuildPlaygroundSceneBatch()
    {
        BuildPlaygroundScene();
    }

    [MenuItem("wam3dgen/Reapply Matte Materials")]
    public static void ReapplyMatteMaterials()
    {
        if (!AssetDatabase.IsValidFolder(WamRoot)) return;

        string[] texGuids = AssetDatabase.FindAssets("t:Texture2D", new[] { WamRoot });
        foreach (string guid in texGuids)
        {
            string path = AssetDatabase.GUIDToAssetPath(guid);
            if (path.ToLowerInvariant().EndsWith("_normal.png"))
            {
                var importer = AssetImporter.GetAtPath(path) as TextureImporter;
                if (importer != null && importer.textureType != TextureImporterType.NormalMap)
                {
                    importer.textureType = TextureImporterType.NormalMap;
                    importer.sRGBTexture = false;
                    importer.SaveAndReimport();
                }
            }
        }

        string[] modelGuids = AssetDatabase.FindAssets("t:Model", new[] { WamRoot });
        foreach (string guid in modelGuids)
        {
            string path = AssetDatabase.GUIDToAssetPath(guid);
            if (!path.EndsWith(".fbx", System.StringComparison.OrdinalIgnoreCase)) continue;
            Wam3dgenImporter.GetOrCreateMatteMaterial(path);
        }

        AssetDatabase.SaveAssets();
    }

    [MenuItem("wam3dgen/Refresh Ground Material")]
    public static void RefreshGround()
    {
        GetOrCreateGroundMaterial();
    }

    public static Material GetOrCreateGroundMaterial()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(GroundTexPath)!);
        Directory.CreateDirectory(Path.GetDirectoryName(GroundMatPath)!);

        bool custom = File.Exists(GroundCustomTexPath);
        string texPath = custom ? GroundCustomTexPath : GroundTexPath;
        if (!custom && !File.Exists(GroundTexPath))
        {
            GeneratePlainTilesTexture(GroundTexPath);
            AssetDatabase.ImportAsset(GroundTexPath, ImportAssetOptions.ForceUpdate);
        }

        if (AssetImporter.GetAtPath(texPath) == null)
            AssetDatabase.ImportAsset(texPath, ImportAssetOptions.ForceUpdate);  // file dropped in, not imported yet
        var texImporter = AssetImporter.GetAtPath(texPath) as TextureImporter;
        if (texImporter != null && (texImporter.wrapMode != TextureWrapMode.Repeat || texImporter.anisoLevel < 8))
        {
            texImporter.maxTextureSize = 1024;
            texImporter.wrapMode = TextureWrapMode.Repeat;
            texImporter.filterMode = FilterMode.Trilinear;
            texImporter.anisoLevel = 8;
            texImporter.sRGBTexture = true;
            texImporter.SaveAndReimport();
        }

        var groundTex = AssetDatabase.LoadAssetAtPath<Texture2D>(texPath);
        var mat = AssetDatabase.LoadAssetAtPath<Material>(GroundMatPath);

        bool isUrp = GraphicsSettings.currentRenderPipeline != null;
        Shader shader = isUrp ? Shader.Find("Universal Render Pipeline/Lit") : Shader.Find("Standard");
        if (shader == null) shader = Shader.Find("Standard");

        if (mat == null)
        {
            mat = new Material(shader);
            AssetDatabase.CreateAsset(mat, GroundMatPath);
        }
        else if (mat.shader != shader)
        {
            mat.shader = shader;
        }

        Wam3dgenImporter.ConfigureMatteMaterial(mat, groundTex, null, isUrp);
        // Plain tiles: 2x2 tiles per repeat * 20 repeats = 1 m tiles across the 40 m map.
        float repeats = custom ? GroundCustomRepeats : 20f;
        var tiling = new Vector2(repeats, repeats);
        mat.mainTextureScale = tiling;
        if (isUrp) mat.SetTextureScale("_BaseMap", tiling);
        else mat.SetTextureScale("_MainTex", tiling);

        EditorUtility.SetDirty(mat);
        AssetDatabase.SaveAssets();
        return mat;
    }

    private static void GeneratePlainTilesTexture(string path)
    {
        const int size = 512;
        const int half = size / 2;
        const int grout = 4;

        var tex = new Texture2D(size, size, TextureFormat.RGBA32, false);
        var pixels = new Color32[size * size];

        Color32 tileA = new Color32(148, 152, 158, 255);
        Color32 tileB = new Color32(134, 138, 144, 255);
        Color32 groutColor = new Color32(92, 96, 102, 255);

        for (int y = 0; y < size; y++)
        {
            int ly = y % half;
            bool isGroutY = ly < grout || ly >= half - grout;
            int ty = y / half;

            for (int x = 0; x < size; x++)
            {
                int lx = x % half;
                bool isGroutX = lx < grout || lx >= half - grout;
                int tx = x / half;

                if (isGroutX || isGroutY)
                {
                    pixels[y * size + x] = groutColor;
                }
                else
                {
                    pixels[y * size + x] = ((tx + ty) % 2 == 0) ? tileA : tileB;
                }
            }
        }

        tex.SetPixels32(pixels);
        tex.Apply();
        File.WriteAllBytes(path, tex.EncodeToPNG());
        Object.DestroyImmediate(tex);
    }

    private static Light CreateLight(string name, Transform parent, Vector3 euler, float intensity, Color color, LightShadows shadows)
    {
        var go = new GameObject(name);
        go.transform.SetParent(parent, false);
        go.transform.rotation = Quaternion.Euler(euler);
        var light = go.AddComponent<Light>();
        light.type = LightType.Directional;
        light.intensity = intensity;
        light.color = color;
        light.shadows = shadows;
        return light;
    }
}
