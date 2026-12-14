using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using UnityEngine.Rendering;

/// <summary>
/// Automatically configures wam3dgen assets imported under Assets/wam3dgen/:
/// - Marks *_normal.png textures as Normal Maps.
/// - Builds and assigns a matte material (Smoothness 0, no specular) wired to
///   *_albedo.png and *_normal.png so characters look right immediately.
/// - Rigged characters (a sibling <name>_rig.json from `wam3dgen-rig`): Generic rig,
///   clips renamed to Idle / Walk / Attack with looping set, and an Animator
///   controller <name>_Animator.controller (Speed float, WalkSpeed float, Attack trigger).
/// </summary>
public class Wam3dgenImporter : AssetPostprocessor
{
    private const string RootFolder = "Assets/wam3dgen/";

    private bool IsWam3dgenAsset =>
        assetPath.Replace('\\', '/').StartsWith(RootFolder, System.StringComparison.OrdinalIgnoreCase);

    private void OnPreprocessTexture()
    {
        if (!IsWam3dgenAsset) return;

        var lower = assetPath.ToLowerInvariant();
        if (lower.EndsWith("_normal.png"))
        {
            var importer = (TextureImporter)assetImporter;
            importer.textureType = TextureImporterType.NormalMap;
            importer.sRGBTexture = false;
            importer.mipmapEnabled = true;
            importer.maxTextureSize = 4096;
        }
        else if (lower.EndsWith("_albedo.png") || lower.EndsWith("_emission.png"))
        {
            var importer = (TextureImporter)assetImporter;
            importer.textureType = TextureImporterType.Default;
            importer.sRGBTexture = true;
            importer.mipmapEnabled = true;
            importer.maxTextureSize = 4096;
        }
    }

    private static bool HasRig(string fbxPath)
    {
        string dir = Path.GetDirectoryName(fbxPath);
        string stem = Path.GetFileNameWithoutExtension(fbxPath);
        return File.Exists(Path.Combine(dir ?? "", stem + "_rig.json"));
    }

    [System.Serializable]
    private class RigJson
    {
        public float walk_speed_per_height, run_speed_per_height, sprint_speed_per_height;
    }

    private struct GaitSpeeds { public float walk, run, sprint; }

    private static GaitSpeeds ReadRigInfo(string fbxPath)
    {
        var g = new GaitSpeeds { walk = 1.58f, run = 0f, sprint = 0f };  // 1.58 = procedural walk
        string json = Path.Combine(Path.GetDirectoryName(fbxPath) ?? "", Path.GetFileNameWithoutExtension(fbxPath) + "_rig.json");
        try
        {
            var j = JsonUtility.FromJson<RigJson>(File.ReadAllText(json));
            if (j != null)
            {
                if (j.walk_speed_per_height > 0.05f) g.walk = j.walk_speed_per_height;
                g.run = j.run_speed_per_height;
                g.sprint = j.sprint_speed_per_height;
            }
        }
        catch (System.Exception) { }
        return g;
    }

    private static void AddFloat(AnimatorController ctrl, string name, float value)
    {
        ctrl.AddParameter(new AnimatorControllerParameter
            { name = name, type = AnimatorControllerParameterType.Float, defaultFloat = value });
    }

    private static string ShortClipName(string name)
    {
        int bar = name.LastIndexOf('|');
        return bar >= 0 ? name.Substring(bar + 1) : name;
    }

    // Bump when import settings change so Unity re-imports existing characters.
    public override uint GetVersion() => 3;

    [System.Serializable] private class ClipJson { public string name; public bool loop; }
    [System.Serializable] private class ClipsJson { public ClipJson[] clips; }

    private static bool ClipLoops(string fbxPath, string clip)
    {
        string json = Path.Combine(Path.GetDirectoryName(fbxPath) ?? "", Path.GetFileNameWithoutExtension(fbxPath) + "_rig.json");
        try
        {
            var info = JsonUtility.FromJson<ClipsJson>(File.ReadAllText(json));
            var c = info?.clips?.FirstOrDefault(x => x.name == clip);
            if (c != null) return c.loop;
        }
        catch (System.Exception) { }
        return clip != "Attack";  // everything but the attack is a cycle
    }

    private void OnPreprocessModel()
    {
        if (!IsWam3dgenAsset || !HasRig(assetPath)) return;
        var mi = (ModelImporter)assetImporter;
        mi.animationType = ModelImporterAnimationType.Generic;
        mi.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
        mi.importAnimation = true;
        mi.bakeAxisConversion = true;  // rigged FBX is exported without Blender's space-transform bake
        mi.resampleCurves = true;
    }

    private void OnPreprocessAnimation()
    {
        if (!IsWam3dgenAsset || !HasRig(assetPath)) return;
        var mi = (ModelImporter)assetImporter;
        var clips = mi.defaultClipAnimations;
        if (clips == null || clips.Length == 0) return;
        foreach (var c in clips)
        {
            string shortName = ShortClipName(c.name);
            c.name = shortName;
            // Loop flags come from <name>_rig.json (written per clip by wam3dgen-rig), so
            // new locomotion clips can't silently import as one-shots and "skate".
            c.loopTime = ClipLoops(assetPath, shortName);
            c.loopPose = c.loopTime;
            c.lockRootRotation = c.lockRootHeightY = c.lockRootPositionXZ = true;
        }
        mi.clipAnimations = clips;
    }

    // Rebuild controllers whenever a rigged FBX (re)imports, so clips never go stale.
    private static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
    {
        bool anyModel = imported.Any(p => p.Replace('\\', '/').StartsWith(RootFolder, System.StringComparison.OrdinalIgnoreCase)
                                          && p.EndsWith(".fbx", System.StringComparison.OrdinalIgnoreCase));
        if (anyModel)
        {
            // New characters appear in the open playground scene without a manual rebuild.
            EditorApplication.delayCall += () =>
            {
                if (!EditorApplication.isPlayingOrWillChangePlaymode) Wam3dgenPlaygroundSetup.SyncCharacters();
            };
        }
        var rigged = imported.Where(p => p.Replace('\\', '/').StartsWith(RootFolder, System.StringComparison.OrdinalIgnoreCase)
                                         && p.EndsWith(".fbx", System.StringComparison.OrdinalIgnoreCase)
                                         && HasRig(p)).ToArray();
        if (rigged.Length == 0) return;
        EditorApplication.delayCall += () =>
        {
            foreach (var p in rigged) GetOrCreateAnimator(p, rebuild: true);
        };
    }

    /// <summary>Animator controller for a rigged wam3dgen FBX, or null for static meshes.</summary>
    public static RuntimeAnimatorController GetOrCreateAnimator(string fbxAssetPath, bool rebuild = false)
    {
        if (!HasRig(fbxAssetPath)) return null;
        var dir = Path.GetDirectoryName(fbxAssetPath)?.Replace('\\', '/');
        var stem = Path.GetFileNameWithoutExtension(fbxAssetPath);
        var existing = AssetDatabase.LoadAssetAtPath<AnimatorController>($"{dir}/{stem}_Animator.controller");
        if (existing != null && !rebuild) return existing;
        var clips = AssetDatabase.LoadAllAssetsAtPath(fbxAssetPath).OfType<AnimationClip>()
            .Where(c => !c.name.StartsWith("__preview__"))
            .ToDictionary(c => ShortClipName(c.name), c => c);
        if (!clips.ContainsKey("Idle") || !clips.ContainsKey("Walk")) return null;

        string ctrlPath = $"{dir}/{stem}_Animator.controller";
        // Rebuild IN PLACE: deleting and recreating the asset would change its GUID
        // and break every scene Animator that references it.
        var ctrl = existing != null ? existing : AnimatorController.CreateAnimatorControllerAtPath(ctrlPath);
        while (ctrl.parameters.Length > 0) ctrl.RemoveParameter(0);
        var oldSm = ctrl.layers[0].stateMachine;
        foreach (var t in oldSm.anyStateTransitions) oldSm.RemoveAnyStateTransition(t);
        foreach (var s in oldSm.states) oldSm.RemoveState(s.state);
        // Old blend trees live as sub-assets of the controller; drop them before rebuilding.
        foreach (var bt in AssetDatabase.LoadAllAssetsAtPath(ctrlPath).OfType<BlendTree>().ToArray())
        {
            AssetDatabase.RemoveObjectFromAsset(bt);
            Object.DestroyImmediate(bt, true);
        }

        var info = ReadRigInfo(fbxAssetPath);
        ctrl.AddParameter("Speed", AnimatorControllerParameterType.Float);
        // Gait: 0 = walk, 1 = run, 2 = sprint (blend-tree position; fractions blend).
        ctrl.AddParameter(new AnimatorControllerParameter
            { name = "Gait", type = AnimatorControllerParameterType.Float, defaultFloat = 1f });
        ctrl.AddParameter(new AnimatorControllerParameter
            { name = "WalkSpeed", type = AnimatorControllerParameterType.Float, defaultFloat = 1f });
        ctrl.AddParameter("Attack", AnimatorControllerParameterType.Trigger);
        // Ground speeds (body heights / s) at which each clip's planted feet don't slide,
        // measured by wam3dgen-rig. The playground moves characters at these paces.
        AddFloat(ctrl, "WalkSpeedPerHeight", info.walk);
        AddFloat(ctrl, "RunSpeedPerHeight", info.run);
        AddFloat(ctrl, "SprintSpeedPerHeight", info.sprint);

        var sm = ctrl.layers[0].stateMachine;
        var idle = sm.AddState("Idle", new Vector3(300, 0));
        idle.motion = clips["Idle"];
        sm.defaultState = idle;

        AnimatorState walk;  // the locomotion state
        if (clips.ContainsKey("Run"))
        {
            walk = ctrl.CreateBlendTreeInController("Locomotion", out BlendTree tree, 0);
            tree.blendType = BlendTreeType.Simple1D;
            tree.blendParameter = "Gait";
            tree.useAutomaticThresholds = false;
            tree.AddChild(clips["Walk"], 0f);
            tree.AddChild(clips["Run"], 1f);
            if (clips.ContainsKey("Sprint")) tree.AddChild(clips["Sprint"], 2f);
        }
        else
        {
            walk = sm.AddState("Walk", new Vector3(300, 100));
            walk.motion = clips["Walk"];
        }
        walk.speedParameter = "WalkSpeed";
        walk.speedParameterActive = true;

        var toWalk = idle.AddTransition(walk);
        toWalk.hasExitTime = false;
        toWalk.duration = 0.12f;
        toWalk.AddCondition(AnimatorConditionMode.Greater, 0.1f, "Speed");
        var toIdle = walk.AddTransition(idle);
        toIdle.hasExitTime = false;
        toIdle.duration = 0.15f;
        toIdle.AddCondition(AnimatorConditionMode.Less, 0.1f, "Speed");

        if (clips.TryGetValue("Attack", out var attackClip))
        {
            var attack = sm.AddState("Attack", new Vector3(560, 50));
            attack.motion = attackClip;
            var any = sm.AddAnyStateTransition(attack);
            any.hasExitTime = false;
            any.duration = 0.05f;
            any.canTransitionToSelf = true;
            any.AddCondition(AnimatorConditionMode.If, 0f, "Attack");
            var back = attack.AddTransition(idle);
            back.hasExitTime = true;
            back.exitTime = 0.92f;
            back.duration = 0.1f;
        }
        EditorUtility.SetDirty(ctrl);
        AssetDatabase.SaveAssets();
        return ctrl;
    }

    private Material OnAssignMaterialModel(Material material, Renderer renderer)
    {
        if (!IsWam3dgenAsset) return null;
        return GetOrCreateMatteMaterial(assetPath);
    }

    public static Material GetOrCreateMatteMaterial(string fbxAssetPath)
    {
        var dir = Path.GetDirectoryName(fbxAssetPath)?.Replace('\\', '/');
        var stem = Path.GetFileNameWithoutExtension(fbxAssetPath);
        if (string.IsNullOrEmpty(dir) || string.IsNullOrEmpty(stem)) return null;

        var matPath = $"{dir}/{stem}_Mat.mat";
        var mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);

        bool isUrp = GraphicsSettings.currentRenderPipeline != null;
        Shader shader = isUrp
            ? Shader.Find("Universal Render Pipeline/Lit")
            : Shader.Find("Standard");
        if (shader == null) shader = Shader.Find("Standard");

        if (mat == null)
        {
            mat = new Material(shader);
            AssetDatabase.CreateAsset(mat, matPath);
        }
        else if (mat.shader != shader)
        {
            mat.shader = shader;
        }

        var albedo = AssetDatabase.LoadAssetAtPath<Texture2D>($"{dir}/{stem}_albedo.png");
        var normal = AssetDatabase.LoadAssetAtPath<Texture2D>($"{dir}/{stem}_normal.png");
        var emission = AssetDatabase.LoadAssetAtPath<Texture2D>($"{dir}/{stem}_emission.png");

        ConfigureMatteMaterial(mat, albedo, normal, isUrp, emission);
        EditorUtility.SetDirty(mat);
        return mat;
    }

    public static void ConfigureMatteMaterial(Material mat, Texture2D albedo, Texture2D normal, bool isUrp, Texture2D emission = null)
    {
        mat.color = Color.white;

        if (isUrp)
        {
            if (albedo != null) mat.SetTexture("_BaseMap", albedo);
            mat.SetColor("_BaseColor", Color.white);
            mat.SetFloat("_Smoothness", 0f);
            mat.SetFloat("_Metallic", 0f);
            mat.SetFloat("_SpecularHighlights", 0f);
            mat.SetFloat("_EnvironmentReflections", 0f);
            mat.EnableKeyword("_SPECULARHIGHLIGHTS_OFF");
            mat.EnableKeyword("_ENVIRONMENTREFLECTIONS_OFF");
        }
        else
        {
            if (albedo != null) mat.SetTexture("_MainTex", albedo);
            mat.SetColor("_Color", Color.white);
            mat.SetFloat("_Glossiness", 0f);
            mat.SetFloat("_Metallic", 0f);
            mat.SetFloat("_SpecularHighlights", 0f);
            mat.SetFloat("_GlossyReflections", 0f);
            mat.EnableKeyword("_SPECULARHIGHLIGHTS_OFF");
            mat.EnableKeyword("_GLOSSYREFLECTIONS_OFF");
        }

        if (normal != null)
        {
            mat.SetTexture("_BumpMap", normal);
            mat.SetFloat("_BumpScale", 1f);
            mat.EnableKeyword("_NORMALMAP");
        }
        else
        {
            mat.SetTexture("_BumpMap", null);
            mat.DisableKeyword("_NORMALMAP");
        }

        if (emission != null)
        {
            mat.SetTexture("_EmissionMap", emission);
            mat.SetColor("_EmissionColor", Color.white * 2.0f);
            mat.EnableKeyword("_EMISSION");
            mat.globalIlluminationFlags = MaterialGlobalIlluminationFlags.RealtimeEmissive;
        }
        else
        {
            mat.SetTexture("_EmissionMap", null);
            mat.SetColor("_EmissionColor", Color.black);
            mat.DisableKeyword("_EMISSION");
        }
    }
}
