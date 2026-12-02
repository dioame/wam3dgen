using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using UnityEngine.Animations;
using UnityEngine.Playables;

/// <summary>
/// Batch-mode check of every rigged wam3dgen character (run by tests/run_unity_rig_test.py
/// on a throwaway copy of unity-playground). Writes rigtest.txt with PASS/FAIL per character:
/// faces +Z, upright, pivot on the hips, controller survives a rebuild, Walk moves the legs,
/// Attack triggers.
/// </summary>
public static class RigTest
{
    static string Alias(string m2m) => m2m switch
    {
        "pelvis" => "hips", "calf_l" => "shin.L", "calf_r" => "shin.R", "foot_l" => "foot.L", _ => m2m,
    };

    static float Param(AnimatorController c, string name)
    {
        var p = c.parameters.FirstOrDefault(x => x.name == name);
        return p != null ? p.defaultFloat : 0f;
    }

    static float c2check(string fbxPath)
    {
        var ctrl = AssetDatabase.LoadAssetAtPath<AnimatorController>(
            Path.Combine(Path.GetDirectoryName(fbxPath), Path.GetFileNameWithoutExtension(fbxPath) + "_Animator.controller").Replace('\\', '/'));
        if (ctrl == null) ctrl = Wam3dgenImporter.GetOrCreateAnimator(fbxPath) as AnimatorController;
        var p = ctrl.parameters.FirstOrDefault(x => x.name == "WalkSpeedPerHeight");
        return p != null ? p.defaultFloat : 0f;
    }

    public static void Run()
    {
        var sb = new StringBuilder();
        int fails = 0;
        var names = Directory.GetDirectories("Assets/wam3dgen")
            .Select(Path.GetFileName)
            .Where(n => File.Exists($"Assets/wam3dgen/{n}/{n}_rig.json") && File.Exists($"Assets/wam3dgen/{n}/{n}.fbx"));
        foreach (var n in names)
        {
            string path = $"Assets/wam3dgen/{n}/{n}.fbx";
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate);
            var go = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(path));
            var all = go.GetComponentsInChildren<Transform>(true);
            // Mesh2Motion bone names first, then wam3dgen's procedural rig names.
            Transform F(string b) => all.FirstOrDefault(x => x.name == b) ?? all.First(x => x.name == Alias(b));
            var walk = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().First(c => c.name == "Walk");

            // 1. facing (toes point +Z in the bind pose) + upright + pivot
            bool m2m = all.Any(x => x.name == "ball_l");
            float lead = m2m ? F("ball_l").position.z - F("foot_l").position.z : 0f;
            walk.SampleAnimation(go, 0f);
            if (!m2m)
            {
                walk.SampleAnimation(go, 4f / 24f);  // procedural walk: left knee leads at frame 4
                lead = F("calf_l").position.z - F("calf_r").position.z;
            }
            Vector3 head = F("head").position, hips = F("pelvis").position, foot = F("foot_l").position;
            bool facing = lead > 0.02f, upright = head.y > hips.y && hips.y > foot.y;
            float wsph = c2check(path);
            float pivotOff = new Vector2(hips.x, hips.z).magnitude;

            // 2. controller: rebuild keeps the same asset, has the right states
            var c1 = Wam3dgenImporter.GetOrCreateAnimator(path, rebuild: true) as AnimatorController;
            string g1 = AssetDatabase.AssetPathToGUID(AssetDatabase.GetAssetPath(c1));
            var c2 = Wam3dgenImporter.GetOrCreateAnimator(path, rebuild: true) as AnimatorController;
            string g2 = AssetDatabase.AssetPathToGUID(AssetDatabase.GetAssetPath(c2));
            var states = c2.layers[0].stateMachine.states.Select(s => s.state.name).OrderBy(x => x).ToArray();

            // 3. runtime: drive the controller through a PlayableGraph (writes bones in edit mode)
            var anim = go.GetComponent<Animator>() ?? go.AddComponent<Animator>();
            anim.applyRootMotion = false;
            anim.cullingMode = AnimatorCullingMode.AlwaysAnimate;  // as the playground sets it
            var graph = PlayableGraph.Create("rigtest");
            graph.SetTimeUpdateMode(DirectorUpdateMode.Manual);
            var ctrlPlayable = AnimatorControllerPlayable.Create(graph, c2);
            var output = AnimationPlayableOutput.Create(graph, "out", anim);
            output.SetSourcePlayable(ctrlPlayable);
            graph.Play();
            ctrlPlayable.SetFloat("Speed", 1f);
            ctrlPlayable.SetFloat("WalkSpeed", 1f);
            float minZ = 9, maxZ = -9;
            // 4 s (several run cycles); judge only the LAST second, so a clip that plays
            // once and freezes (feet "skating") fails.
            for (int i = 0; i < 240; i++)
            {
                graph.Evaluate(1f / 60f);
                if (i < 180) continue;
                float z = F("calf_l").position.z;
                minZ = Mathf.Min(minZ, z); maxZ = Mathf.Max(maxZ, z);
            }
            var cur = ctrlPlayable.GetCurrentAnimatorStateInfo(0);
            bool inWalk = cur.IsName("Locomotion") || cur.IsName("Walk");
            float swing = maxZ - minZ;
            ctrlPlayable.SetTrigger("Attack");
            graph.Evaluate(0.1f); graph.Evaluate(0.05f);
            bool inAttack = ctrlPlayable.GetCurrentAnimatorStateInfo(0).IsName("Attack") || ctrlPlayable.GetNextAnimatorStateInfo(0).IsName("Attack");
            graph.Destroy();

            float run = Param(c2, "RunSpeedPerHeight"), sprint = Param(c2, "SprintSpeedPerHeight");
            var allClips = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>()
                .Where(c => !c.name.StartsWith("__preview__")).ToList();
            var notLooping = allClips.Where(c => c.name != "Attack" && !c.isLooping).Select(c => c.name).ToArray();
            bool loops = notLooping.Length == 0;
            bool gaits = !m2m || (states.Contains("Locomotion") && run > wsph && sprint > run);
            bool ok = facing && upright && pivotOff < 0.06f && g1 == g2 && states.Length == 3 && inWalk
                      && swing > 0.05f && inAttack && wsph > 0.05f && gaits && loops;
            if (!ok) fails++;
            sb.AppendLine($"{(ok ? "PASS" : "FAIL")} {n}: faces +Z {facing} (knee lead {lead:+0.000;-0.000}), upright {upright}, " +
                          $"hips off pivot {pivotOff:F3} m, controller kept on rebuild {g1 == g2}, states [{string.Join(",", states)}], " +
                          $"Walk playing {inWalk}, knee swing in 4th second {swing:F2} m, cycles loop {(loops ? "yes" : "NO: " + string.Join(",", notLooping))}, Attack triggers {inAttack}, speeds walk/run/sprint {wsph:F2}/{run:F2}/{sprint:F2} heights/s, rig {(m2m ? "mesh2motion" : "procedural")}");
            Object.DestroyImmediate(go);
        }
        sb.AppendLine(fails == 0 ? "ALL PASS" : $"{fails} FAILED");
        File.WriteAllText("rigtest.txt", sb.ToString());
    }
}
