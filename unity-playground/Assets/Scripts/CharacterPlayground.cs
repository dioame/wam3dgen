using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Interactive character testing playground for wam3dgen assets.
/// Orbit/zoom/pan the camera, cycle characters, toggle turntable spin,
/// or switch between Single Showcase and full Lineup view.
/// </summary>
public class CharacterPlayground : MonoBehaviour
{
    [Header("Characters")]
    public List<GameObject> characters = new List<GameObject>();
    public Transform stageRoot;

    [Header("Orbit Camera")]
    public Camera orbitCamera;
    public float orbitSpeed = 240f;
    public float zoomSpeed = 2.5f;
    public float panSpeed = 0.004f;
    public float minDistance = 0.6f;
    public float maxDistance = 20f;

    [Header("Turntable")]
    public bool autoRotate = false;
    public float rotateSpeed = 25f;

    [Header("Lineup")]
    public bool lineupMode = false;
    public float lineupSpacing = 2.0f;

    [Header("Lighting")]
    public Light keyLight;
    public Light fillLight;
    public Light rimLight;

    private int _currentIndex;
    private float _yaw = 180f;
    private float _pitch = 14f;
    private float _distance = 3.2f;
    private Vector3 _targetOffset = new Vector3(0f, 0.9f, 0f);
    private int _lightingPreset;

    private readonly string[] _lightingNames = { "Studio Neutral", "Bright Flat", "Dramatic Rim" };
    private int _cachedTriangles;
    private float _cachedHeight;

    private void Start()
    {
        if (orbitCamera == null) orbitCamera = Camera.main;
        ApplyMode();
        FrameCurrent();
    }

    private void Update()
    {
        HandleKeyboard();
        HandleMouseOrbit();

        if (autoRotate && stageRoot != null)
        {
            if (lineupMode)
            {
                foreach (var c in characters)
                {
                    if (c != null) c.transform.Rotate(Vector3.up, rotateSpeed * Time.deltaTime, Space.World);
                }
            }
            else if (characters.Count > 0 && characters[_currentIndex] != null)
            {
                characters[_currentIndex].transform.Rotate(Vector3.up, rotateSpeed * Time.deltaTime, Space.World);
            }
        }

        UpdateCameraTransform();
    }

    private void HandleKeyboard()
    {
        if (Input.GetKeyDown(KeyCode.RightArrow) || Input.GetKeyDown(KeyCode.D))
        {
            SelectCharacter(_currentIndex + 1);
        }
        else if (Input.GetKeyDown(KeyCode.LeftArrow) || Input.GetKeyDown(KeyCode.A))
        {
            SelectCharacter(_currentIndex - 1);
        }
        else if (Input.GetKeyDown(KeyCode.Space))
        {
            autoRotate = !autoRotate;
        }
        else if (Input.GetKeyDown(KeyCode.L))
        {
            ToggleLineup();
        }
        else if (Input.GetKeyDown(KeyCode.R))
        {
            FrameCurrent();
        }
        else if (Input.GetKeyDown(KeyCode.T))
        {
            CycleLighting();
        }
    }

    private void HandleMouseOrbit()
    {
        // Ignore mouse drags over the HUD panel on the top-left
        if (Input.mousePosition.x < 290 && Input.mousePosition.y > Screen.height - 290)
            return;

        if (Input.GetMouseButton(0))
        {
            _yaw += Input.GetAxis("Mouse X") * orbitSpeed * Time.deltaTime;
            _pitch -= Input.GetAxis("Mouse Y") * orbitSpeed * Time.deltaTime;
            _pitch = Mathf.Clamp(_pitch, -30f, 80f);
        }

        if (Input.GetMouseButton(1) || Input.GetMouseButton(2))
        {
            if (orbitCamera != null)
            {
                Vector3 right = orbitCamera.transform.right;
                Vector3 up = orbitCamera.transform.up;
                float scale = _distance * panSpeed;
                _targetOffset -= right * (Input.GetAxis("Mouse X") * scale * 50f);
                _targetOffset -= up * (Input.GetAxis("Mouse Y") * scale * 50f);
            }
        }

        float scroll = Input.GetAxis("Mouse ScrollWheel");
        if (Mathf.Abs(scroll) > 0.0001f)
        {
            _distance = Mathf.Clamp(_distance - scroll * zoomSpeed * Mathf.Max(1f, _distance * 0.5f), minDistance, maxDistance);
        }
    }

    private void UpdateCameraTransform()
    {
        if (orbitCamera == null) return;
        Quaternion rot = Quaternion.Euler(_pitch, _yaw, 0f);
        Vector3 dir = rot * Vector3.back;
        orbitCamera.transform.position = _targetOffset + dir * _distance;
        orbitCamera.transform.LookAt(_targetOffset);
    }

    public void SelectCharacter(int index)
    {
        if (characters.Count == 0) return;
        _currentIndex = ((index % characters.Count) + characters.Count) % characters.Count;
        lineupMode = false;
        ApplyMode();
        FrameCurrent();
    }

    public void ToggleLineup()
    {
        lineupMode = !lineupMode;
        ApplyMode();
        FrameCurrent();
    }

    public void ApplyMode()
    {
        if (characters.Count == 0) return;

        if (lineupMode)
        {
            float totalWidth = (characters.Count - 1) * lineupSpacing;
            float startX = -totalWidth * 0.5f;
            for (int i = 0; i < characters.Count; i++)
            {
                var c = characters[i];
                if (c == null) continue;
                c.SetActive(true);
                c.transform.localPosition = new Vector3(startX + i * lineupSpacing, 0f, 0f);
                c.transform.localRotation = Quaternion.identity;
            }
        }
        else
        {
            for (int i = 0; i < characters.Count; i++)
            {
                var c = characters[i];
                if (c == null) continue;
                bool active = i == _currentIndex;
                c.SetActive(active);
                if (active)
                {
                    c.transform.localPosition = Vector3.zero;
                    c.transform.localRotation = Quaternion.identity;
                }
            }
        }

        UpdateStats();
    }

    public void FrameCurrent()
    {
        _yaw = 180f;
        _pitch = 12f;

        Bounds b = ComputeVisibleBounds();
        if (b.size.sqrMagnitude > 0.0001f)
        {
            _targetOffset = b.center;
            float radius = Mathf.Max(b.extents.x, b.extents.y, b.extents.z);
            _distance = Mathf.Clamp(radius * 3.1f, minDistance, maxDistance);
        }
        else
        {
            _targetOffset = new Vector3(0f, 0.9f, 0f);
            _distance = 3.2f;
        }
    }

    private Bounds ComputeVisibleBounds()
    {
        Bounds combined = new Bounds();
        bool hasAny = false;

        foreach (var c in characters)
        {
            if (c == null || !c.activeInHierarchy) continue;
            foreach (var r in c.GetComponentsInChildren<Renderer>())
            {
                if (!hasAny)
                {
                    combined = r.bounds;
                    hasAny = true;
                }
                else
                {
                    combined.Encapsulate(r.bounds);
                }
            }
        }
        return combined;
    }

    private void UpdateStats()
    {
        _cachedTriangles = 0;
        _cachedHeight = 0f;

        if (characters.Count == 0) return;

        Bounds b = ComputeVisibleBounds();
        _cachedHeight = b.size.y;

        if (lineupMode)
        {
            foreach (var c in characters) _cachedTriangles += CountTriangles(c);
        }
        else if (characters[_currentIndex] != null)
        {
            _cachedTriangles = CountTriangles(characters[_currentIndex]);
        }
    }

    private static int CountTriangles(GameObject go)
    {
        if (go == null) return 0;
        int tris = 0;
        foreach (var mf in go.GetComponentsInChildren<MeshFilter>())
        {
            if (mf.sharedMesh != null) tris += mf.sharedMesh.triangles.Length / 3;
        }
        foreach (var smr in go.GetComponentsInChildren<SkinnedMeshRenderer>())
        {
            if (smr.sharedMesh != null) tris += smr.sharedMesh.triangles.Length / 3;
        }
        return tris;
    }

    public void CycleLighting()
    {
        _lightingPreset = (_lightingPreset + 1) % _lightingNames.Length;
        switch (_lightingPreset)
        {
            case 0: // Studio Neutral
                if (keyLight != null) { keyLight.intensity = 1.15f; keyLight.color = new Color(1f, 0.98f, 0.95f); }
                if (fillLight != null) { fillLight.intensity = 0.45f; fillLight.color = new Color(0.85f, 0.92f, 1f); }
                if (rimLight != null) { rimLight.intensity = 0.55f; rimLight.color = new Color(1f, 0.95f, 0.88f); }
                RenderSettings.ambientIntensity = 0.85f;
                break;
            case 1: // Bright Flat (best for checking baked albedo)
                if (keyLight != null) { keyLight.intensity = 0.9f; keyLight.color = Color.white; }
                if (fillLight != null) { fillLight.intensity = 0.75f; fillLight.color = Color.white; }
                if (rimLight != null) { rimLight.intensity = 0.35f; rimLight.color = Color.white; }
                RenderSettings.ambientIntensity = 1.2f;
                break;
            case 2: // Dramatic Rim
                if (keyLight != null) { keyLight.intensity = 1.5f; keyLight.color = new Color(1f, 0.92f, 0.82f); }
                if (fillLight != null) { fillLight.intensity = 0.2f; fillLight.color = new Color(0.6f, 0.75f, 1f); }
                if (rimLight != null) { rimLight.intensity = 1.2f; rimLight.color = new Color(0.75f, 0.88f, 1f); }
                RenderSettings.ambientIntensity = 0.35f;
                break;
        }
    }

    private void OnGUI()
    {
        GUILayout.BeginArea(new Rect(14, 14, 270, 265), GUI.skin.box);

        GUILayout.Label("<b>wam3dgen Unity Playground</b>");
        GUILayout.Space(4);

        if (characters.Count == 0)
        {
            GUILayout.Label("No characters in stage.");
            GUILayout.Label("Run: uv run wam3dgen-sync");
            GUILayout.Label("Then: wam3dgen > Rebuild Playground Scene");
        }
        else
        {
            string title = lineupMode
                ? $"Lineup ({characters.Count} characters)"
                : $"{_currentIndex + 1}/{characters.Count}: {characters[_currentIndex].name}";
            GUILayout.Label(title);
            GUILayout.Label($"Height: {_cachedHeight:F2} m   |   Tris: {_cachedTriangles:N0}");
            GUILayout.Space(6);

            GUILayout.BeginHorizontal();
            if (GUILayout.Button("< Prev (A)")) SelectCharacter(_currentIndex - 1);
            if (GUILayout.Button("Next (D) >")) SelectCharacter(_currentIndex + 1);
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            if (GUILayout.Button(lineupMode ? "Single View (L)" : "Lineup View (L)")) ToggleLineup();
            if (GUILayout.Button(autoRotate ? "Stop Spin (Space)" : "Turntable (Space)")) autoRotate = !autoRotate;
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            if (GUILayout.Button($"Light: {_lightingNames[_lightingPreset]} (T)")) CycleLighting();
            GUILayout.EndHorizontal();

            if (GUILayout.Button("Reset Camera (R)")) FrameCurrent();
        }

        GUILayout.Space(6);
        GUILayout.Label("LMB: Orbit | Scroll: Zoom | RMB: Pan");
        GUILayout.EndArea();
    }
}
