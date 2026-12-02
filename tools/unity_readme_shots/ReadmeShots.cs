using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

/// <summary>
/// Batch-mode README screenshots of the Unity playground (run by tools/make_unity_screenshots.py
/// on a throwaway copy of unity-playground). Builds the real playground scene, poses rigged
/// characters with their actual clips, and renders through a Unity camera into ./shots/.
/// Must run WITHOUT -nographics (it needs the GPU to render).
/// </summary>
public static class ReadmeShots
{
    static string Out => Path.GetFullPath("shots");

    public static void Run()
    {
        Directory.CreateDirectory(Out);
        Wam3dgenPlaygroundSetup.BuildPlaygroundScene();
        var pg = Object.FindFirstObjectByType<CharacterPlayground>();
        var chars = pg.characters.Where(c => c != null).ToList();
        pg.enabled = false;  // we pose and place everything ourselves
        Object.FindObjectsByType<Camera>(FindObjectsSortMode.None).ToList().ForEach(c => c.enabled = false);
        var sceneCam = Object.FindObjectsByType<Camera>(FindObjectsInactive.Include, FindObjectsSortMode.None).FirstOrDefault();

        var camGo = new GameObject("ReadmeCam");
        var cam = camGo.AddComponent<Camera>();
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = sceneCam != null ? sceneCam.backgroundColor : new Color(0.18f, 0.22f, 0.16f);
        cam.nearClipPlane = 0.05f;
        cam.farClipPlane = 200f;
        cam.allowMSAA = true;
        QualitySettings.shadowDistance = 40f;
        QualitySettings.antiAliasing = 8;

        // ---- 1. Hero: characters side by side on the playground ground, idle pose
        float x = 0f;
        foreach (var c in chars)
        {
            c.transform.position = new Vector3(x, 0, 0);
            c.transform.rotation = Quaternion.Euler(0, 15f, 0);  // slight turn toward the camera
            Pose(c, "Idle", 0.35f);
            x += Mathf.Max(1.2f, Height(c) * 0.9f);
        }
        float mid = (x - Mathf.Max(1.2f, Height(chars.Last()) * 0.9f)) / 2f;
        float tall = chars.Max(Height);
        cam.orthographic = false;
        cam.fieldOfView = 30f;
        cam.transform.position = new Vector3(mid + 2.2f, tall * 1.05f, tall * 3.1f + x * 0.55f);
        cam.transform.LookAt(new Vector3(mid, tall * 0.5f, 0));
        Shot(cam, "hero", 1600, 900);

        // ---- 2. Animation strips: each character alone, side view, real clip poses
        foreach (var c in chars) c.SetActive(false);
        foreach (var c in chars)
        {
            c.SetActive(true);
            c.transform.position = Vector3.zero;
            c.transform.rotation = Quaternion.identity;  // faces +Z
            float h = Height(c);
            cam.orthographic = true;
            cam.orthographicSize = h * 0.62f;
            // Three-quarter side view from the character's right-front.
            cam.transform.position = new Vector3(h * 4f, h * 0.75f, h * 1.6f);
            cam.transform.LookAt(new Vector3(0, h * 0.48f, 0));
            foreach (var (clip, fracs) in new[] {
                ("Run", new[] { 0f, .25f, .5f, .75f }), ("Sprint", new[] { 0f, .25f, .5f, .75f }),
                ("Attack", new[] { 0f, .3f, .5f, .7f }), ("Walk", new[] { 0f, .25f, .5f, .75f }) })
            {
                for (int i = 0; i < fracs.Length; i++)
                {
                    if (!Pose(c, clip, fracs[i])) break;
                    ShotBaked(cam, c, $"{c.name}_{clip.ToLower()}_{i}", 520, 520);
                }
            }
            c.SetActive(false);
        }
        Debug.Log("README SHOTS DONE");
    }

    static float Height(GameObject go)
    {
        var r = go.GetComponentInChildren<Renderer>();
        return r != null && r.bounds.size.y > 0.1f ? r.bounds.size.y : 1.8f;
    }

    static bool Pose(GameObject go, string clipName, float frac)
    {
        string path = PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(go);
        var clip = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>()
            .FirstOrDefault(c => c.name == clipName);
        if (clip == null) return false;
        clip.SampleAnimation(go, frac * clip.length);
        return true;
    }

    /// <summary>
    /// In batch mode the editor never ticks a frame between renders, so skinned meshes
    /// keep the first pose. Bake the current pose into a plain mesh and render that.
    /// </summary>
    static void ShotBaked(Camera cam, GameObject go, string name, int w, int h)
    {
        var temps = new System.Collections.Generic.List<GameObject>();
        var smrs = go.GetComponentsInChildren<SkinnedMeshRenderer>();
        foreach (var smr in smrs)
        {
            var mesh = new Mesh();
            smr.BakeMesh(mesh, true);
            var t = new GameObject("baked");
            t.transform.SetPositionAndRotation(smr.transform.position, smr.transform.rotation);
            t.AddComponent<MeshFilter>().sharedMesh = mesh;
            var mr = t.AddComponent<MeshRenderer>();
            mr.sharedMaterials = smr.sharedMaterials;
            temps.Add(t);
            smr.enabled = false;
        }
        Shot(cam, name, w, h);
        foreach (var smr in smrs) smr.enabled = true;
        foreach (var t in temps)
        {
            Object.DestroyImmediate(t.GetComponent<MeshFilter>().sharedMesh);
            Object.DestroyImmediate(t);
        }
    }

    static void Shot(Camera cam, string name, int w, int h)
    {
        var rt = new RenderTexture(w, h, 24) { antiAliasing = 8 };
        cam.targetTexture = rt;
        cam.Render();
        RenderTexture.active = rt;
        var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
        tex.ReadPixels(new Rect(0, 0, w, h), 0, 0);
        tex.Apply();
        File.WriteAllBytes(Path.Combine(Out, name + ".png"), tex.EncodeToPNG());
        cam.targetTexture = null;
        RenderTexture.active = null;
        Object.DestroyImmediate(rt);
        Object.DestroyImmediate(tex);
    }
}
