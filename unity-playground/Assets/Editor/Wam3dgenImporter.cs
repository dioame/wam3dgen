using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;

/// <summary>
/// Automatically configures wam3dgen assets imported under Assets/wam3dgen/:
/// - Marks *_normal.png textures as Normal Maps.
/// - Builds and assigns a matte material (Smoothness 0, no specular) wired to
///   *_albedo.png and *_normal.png so characters look right immediately.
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
        else if (lower.EndsWith("_albedo.png"))
        {
            var importer = (TextureImporter)assetImporter;
            importer.textureType = TextureImporterType.Default;
            importer.sRGBTexture = true;
            importer.mipmapEnabled = true;
            importer.maxTextureSize = 4096;
        }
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

        ConfigureMatteMaterial(mat, albedo, normal, isUrp);
        EditorUtility.SetDirty(mat);
        return mat;
    }

    public static void ConfigureMatteMaterial(Material mat, Texture2D albedo, Texture2D normal, bool isUrp)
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
    }
}
