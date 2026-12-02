using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;

/// <summary>
/// Builds and populates Assets/Scenes/Playground.unity with all characters
/// imported under Assets/wam3dgen/.
/// </summary>
public static class Wam3dgenPlaygroundSetup
{
    private const string WamRoot = "Assets/wam3dgen";
    private const string ScenePath = "Assets/Scenes/Playground.unity";

    [MenuItem("wam3dgen/Rebuild Playground Scene")]
    public static void BuildPlaygroundScene()
    {
        ReapplyMatteMaterials();

        Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

        // Ambient studio lighting
        RenderSettings.ambientMode = AmbientMode.Trilight;
        RenderSettings.ambientSkyColor = new Color(0.55f, 0.60f, 0.68f);
        RenderSettings.ambientEquatorColor = new Color(0.45f, 0.46f, 0.48f);
        RenderSettings.ambientGroundColor = new Color(0.28f, 0.27f, 0.26f);
        RenderSettings.ambientIntensity = 0.85f;

        // Studio floor
        GameObject floor = GameObject.CreatePrimitive(PrimitiveType.Plane);
        floor.name = "StudioFloor";
        floor.transform.position = Vector3.zero;
        floor.transform.localScale = new Vector3(4f, 1f, 4f);
        var floorRenderer = floor.GetComponent<Renderer>();
        if (floorRenderer != null)
        {
            floorRenderer.sharedMaterial = GetOrCreateStudioMaterial("Assets/Materials/StudioFloor.mat", new Color(0.22f, 0.23f, 0.26f));
        }

        // Turntable pedestal disk (subtle 1.2m diameter marker at origin)
        GameObject pedestal = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
        pedestal.name = "OriginPad";
        pedestal.transform.position = new Vector3(0f, -0.025f, 0f);
        pedestal.transform.localScale = new Vector3(1.4f, 0.025f, 1.4f);
        var pedRenderer = pedestal.GetComponent<Renderer>();
        if (pedRenderer != null)
        {
            pedRenderer.sharedMaterial = GetOrCreateStudioMaterial("Assets/Materials/OriginPad.mat", new Color(0.30f, 0.32f, 0.36f));
        }

        // 3-point studio lighting
        GameObject lightsRoot = new GameObject("StudioLights");
        Light key = CreateLight("KeyLight", lightsRoot.transform, new Vector3(35f, -145f, 0f), 1.15f, new Color(1f, 0.98f, 0.95f), LightShadows.Soft);
        Light fill = CreateLight("FillLight", lightsRoot.transform, new Vector3(20f, 125f, 0f), 0.45f, new Color(0.85f, 0.92f, 1f), LightShadows.None);
        Light rim = CreateLight("RimLight", lightsRoot.transform, new Vector3(25f, 20f, 0f), 0.55f, new Color(1f, 0.95f, 0.88f), LightShadows.None);

        // Main Camera
        GameObject camGo = new GameObject("Main Camera");
        camGo.tag = "MainCamera";
        Camera cam = camGo.AddComponent<Camera>();
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = new Color(0.14f, 0.15f, 0.18f);
        cam.fieldOfView = 38f;
        cam.nearClipPlane = 0.05f;
        camGo.AddComponent<AudioListener>();
        camGo.transform.position = new Vector3(0f, 1.4f, 3.2f);
        camGo.transform.LookAt(new Vector3(0f, 0.9f, 0f));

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

                GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
                if (prefab == null) continue;

                GameObject instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
                instance.name = Path.GetFileNameWithoutExtension(path);
                instance.transform.SetParent(stageRoot.transform, false);
                instance.transform.localPosition = Vector3.zero;
                instance.transform.localRotation = Quaternion.identity;

                // Ensure matte material is assigned on all renderers
                Material mat = Wam3dgenImporter.GetOrCreateMatteMaterial(path);
                if (mat != null)
                {
                    foreach (var r in instance.GetComponentsInChildren<Renderer>(true))
                    {
                        r.sharedMaterial = mat;
                    }
                }

                spawned.Add(instance);
            }
        }

        // Playground Controller
        GameObject controllerGo = new GameObject("PlaygroundController");
        CharacterPlayground playground = controllerGo.AddComponent<CharacterPlayground>();
        playground.characters = spawned;
        playground.stageRoot = stageRoot.transform;
        playground.orbitCamera = cam;
        playground.keyLight = key;
        playground.fillLight = fill;
        playground.rimLight = rim;

        // Lay out characters in lineup for immediate Scene-view inspection;
        // pressing Play activates interactive single/lineup controls.
        playground.lineupMode = true;
        playground.ApplyMode();

        Directory.CreateDirectory(Path.GetDirectoryName(ScenePath)!);
        EditorSceneManager.SaveScene(scene, ScenePath);
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        Debug.Log($"[wam3dgen] Built {ScenePath} with {spawned.Count} character(s).");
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

    private static Material GetOrCreateStudioMaterial(string path, Color color)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
        bool isUrp = GraphicsSettings.currentRenderPipeline != null;
        Shader shader = isUrp ? Shader.Find("Universal Render Pipeline/Lit") : Shader.Find("Standard");
        if (shader == null) shader = Shader.Find("Standard");

        if (mat == null)
        {
            mat = new Material(shader);
            AssetDatabase.CreateAsset(mat, path);
        }

        mat.color = color;
        if (isUrp)
        {
            mat.SetColor("_BaseColor", color);
            mat.SetFloat("_Smoothness", 0.15f);
        }
        else
        {
            mat.SetColor("_Color", color);
            mat.SetFloat("_Glossiness", 0.15f);
        }
        EditorUtility.SetDirty(mat);
        return mat;
    }
}
