using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Interactive isometric character testing playground for wam3dgen assets.
/// - Isometric mode (default): matches callofbisdak's 40x40 map & 30°/45° orthographic camera.
///   Move the active character with WASD / Arrow keys: run (hold Shift to sprint, Ctrl to walk),
///   press Space to perform a melee attack animation with slash arc VFX.
/// - Orbit mode (press C): free perspective orbit around the character(s).
/// </summary>
public class CharacterPlayground : MonoBehaviour
{
    [Header("Characters")]
    public List<GameObject> characters = new List<GameObject>();
    public Transform stageRoot;

    [Header("Map & Movement")]
    public float mapHalfSize = 20f;
    public float moveSpeed = 5.5f;
    public float turnSpeed = 14f;

    [Header("Procedural Animation")]
    public float walkCycleSpeed = 11f;
    public float walkBobHeight = 0.12f;
    public float walkTiltAngle = 8f;
    public float walkForwardLean = 9f;
    public float attackDuration = 0.38f;
    public float attackLungeDistance = 0.55f;

    [Header("Camera")]
    public Camera orbitCamera;
    public bool isometricMode = true;
    public float isoOrthoSize = 6f;
    public float minOrthoSize = 1.5f;
    public float maxOrthoSize = 16f;
    public float isoPitch = 30f;
    public float isoYaw = 45f;
    public float isoDistance = 20f;

    [Header("Free Orbit Camera")]
    public float orbitSpeed = 240f;
    public float zoomSpeed = 2.5f;
    public float panSpeed = 0.004f;
    public float minDistance = 0.6f;
    public float maxDistance = 25f;

    [Header("Turntable & Lineup")]
    public bool autoRotate = false;
    public float rotateSpeed = 25f;
    public bool lineupMode = false;
    public float lineupSpacing = 2.2f;

    [Header("Lighting")]
    public Light keyLight;
    public Light fillLight;
    public Light rimLight;

    private int _currentIndex;
    private float _yaw = 180f;
    private float _pitch = 14f;
    private float _distance = 3.2f;
    private Vector3 _targetOffset = new Vector3(0f, 0.9f, 0f);
    private Vector3 _isoFocus = Vector3.zero;
    private int _lightingPreset;

    // Logical transform + procedural animation state for the active character
    private Vector3 _charLogicalPos = Vector3.zero;
    private float _charLogicalYaw = 0f;
    private Vector3 _charBaseScale = Vector3.one;
    private float _walkPhase;
    private float _walkBlend;
    private bool _isAttacking;
    private float _attackTimer;
    private int _attackCombo; // alternates left/right swing

    // Procedural slash arc VFX
    private GameObject _slashArcGo;
    private Material _slashArcMat;

    private readonly string[] _lightingNames = { "Daylight Iso", "Bright Flat", "Dramatic Rim" };
    private int _cachedTriangles;
    private float _cachedHeight;

    private void Start()
    {
        if (orbitCamera == null) orbitCamera = Camera.main;
        GameObject ground = GameObject.Find("Ground");
        if (ground != null) mapHalfSize = ground.transform.lossyScale.x * 5f;

        CreateSlashArcVfx();
        // Start Play Mode on the active character so WASD walk + Space attack work immediately (press L for Lineup).
        lineupMode = false;
        ApplyMode();
        ApplyCameraMode(true);
    }

    private void OnDestroy()
    {
        if (_slashArcGo != null) Destroy(_slashArcGo);
        if (_slashArcMat != null) Destroy(_slashArcMat);
    }

    private void Update()
    {
        HandleHotkeys();

        bool isMoving = false;
        if (isometricMode)
        {
            isMoving = HandleIsometricMovement();
            HandleIsometricCamera();
        }
        else
        {
            HandleOrbitMouse();
            UpdateOrbitCameraTransform();
        }

        if (autoRotate)
        {
            if (lineupMode)
            {
                foreach (var c in characters)
                {
                    if (c != null) c.transform.Rotate(Vector3.up, rotateSpeed * Time.deltaTime, Space.World);
                }
            }
            else
            {
                _charLogicalYaw += rotateSpeed * Time.deltaTime;
            }
        }

        if (!lineupMode)
        {
            UpdateProceduralAnimation(isMoving);
        }
    }

    private void HandleHotkeys()
    {
        if (Input.GetKeyDown(KeyCode.E) || Input.GetKeyDown(KeyCode.Tab))
        {
            SelectCharacter(_currentIndex + 1);
        }
        else if (Input.GetKeyDown(KeyCode.Q))
        {
            SelectCharacter(_currentIndex - 1);
        }
        else if (Input.GetKeyDown(KeyCode.Space))
        {
            TriggerAttack();
        }
        else if (Input.GetKeyDown(KeyCode.V))
        {
            autoRotate = !autoRotate;
        }
        else if (Input.GetKeyDown(KeyCode.L))
        {
            ToggleLineup();
        }
        else if (Input.GetKeyDown(KeyCode.C))
        {
            isometricMode = !isometricMode;
            ApplyCameraMode(true);
        }
        else if (Input.GetKeyDown(KeyCode.R))
        {
            ResetView();
        }
        else if (Input.GetKeyDown(KeyCode.T))
        {
            CycleLighting();
        }
    }

    public void TriggerAttack()
    {
        if (characters.Count == 0) return;
        if (lineupMode)
        {
            // Switch to single mode so the active character can attack cleanly
            lineupMode = false;
            ApplyMode();
        }

        _isAttacking = true;
        _attackTimer = 0f;
        _attackCombo = (_attackCombo + 1) % 2;

        var active = characters[_currentIndex];
        if (active != null)
        {
            var anim = active.GetComponentInChildren<Animator>();
            if (anim != null && anim.runtimeAnimatorController != null)
            {
                anim.SetTrigger("Attack");
                // Keep the slow-down / slash VFX in sync with the real clip.
                foreach (var clip in anim.runtimeAnimatorController.animationClips)
                {
                    if (clip.name.EndsWith("Attack")) { _attackClipLength = clip.length; break; }
                }
            }
        }
    }

    // Length of the rigged character's Attack clip (0 = procedural attack).
    private float _attackClipLength;

    private static Animator RiggedAnimator(GameObject go)
    {
        var anim = go.GetComponentInChildren<Animator>();
        return anim != null && anim.runtimeAnimatorController != null ? anim : null;
    }

    /// <summary>
    /// Walk clip playback rate so the feet roughly match the ground speed.
    /// The wam3dgen walk cycle covers about 1.58 x body height per second at rate 1.
    /// </summary>
    private float WalkClipRate(GameObject go)
    {
        // Rigged characters move at their clip's natural pace (EffectiveMoveSpeed),
        // so the clip plays at 1x and slows down with the attack slow-down.
        return _isAttacking ? 0.5f : 1f;
    }

    /// <summary>
    /// Speed at which the Walk clip's planted feet don't slide: the controller's
    /// WalkSpeedPerHeight (measured by wam3dgen-rig) x the character's height.
    /// Static meshes keep the old moveSpeed.
    /// </summary>
    private float EffectiveMoveSpeed(GameObject go)
    {
        var rigged = go != null ? RiggedAnimator(go) : null;
        if (rigged == null) return moveSpeed;
        float walk = 1.58f, run = 0f, sprint = 0f;
        foreach (var p in rigged.parameters)
        {
            if (p.name == "WalkSpeedPerHeight" && p.defaultFloat > 0.05f) walk = p.defaultFloat;
            else if (p.name == "RunSpeedPerHeight") run = p.defaultFloat;
            else if (p.name == "SprintSpeedPerHeight") sprint = p.defaultFloat;
        }
        // Same piecewise blend as the Locomotion blend tree (Gait 0 walk, 1 run, 2 sprint).
        float perHeight = walk;
        if (run > 0.05f)
        {
            perHeight = _gait <= 1f ? Mathf.Lerp(walk, run, _gait)
                                    : Mathf.Lerp(run, sprint > 0.05f ? sprint : run, _gait - 1f);
        }
        if (_rigHeight <= 0f || _rigHeightOwner != go)
        {
            // Measure once, in the bind pose, so the animation doesn't change it.
            _rigHeightOwner = go;
            _rigHeight = 1.8f;
            var r = go.GetComponentInChildren<Renderer>();
            if (r != null && r.bounds.size.y > 0.1f) _rigHeight = r.bounds.size.y;
        }
        return perHeight * _rigHeight;
    }

    [Header("Gaits (rigged characters)")]
    [Tooltip("How fast walk/run/sprint blend into each other.")]
    public float gaitBlendSpeed = 4f;
    // 0 = walk, 1 = run (default), 2 = sprint. WASD runs, Shift sprints, Ctrl walks.
    private float _gait = 1f;

    private static float TargetGait()
    {
        if (Input.GetKey(KeyCode.LeftShift) || Input.GetKey(KeyCode.RightShift)) return 2f;
        if (Input.GetKey(KeyCode.LeftControl) || Input.GetKey(KeyCode.RightControl)) return 0f;
        return 1f;
    }

    private float _rigHeight;
    private GameObject _rigHeightOwner;

    private bool HandleIsometricMovement()
    {
        if (characters.Count == 0 || orbitCamera == null) return false;

        float h = Input.GetAxisRaw("Horizontal");
        float v = Input.GetAxisRaw("Vertical");
        if (Mathf.Abs(h) < 0.01f && Mathf.Abs(v) < 0.01f) return false;

        Vector3 camFwd = orbitCamera.transform.forward;
        camFwd.y = 0f;
        camFwd.Normalize();
        Vector3 camRight = orbitCamera.transform.right;
        camRight.y = 0f;
        camRight.Normalize();

        Vector3 moveDir = (camFwd * v + camRight * h).normalized;
        float limit = Mathf.Max(1f, mapHalfSize - 0.8f);

        if (lineupMode)
        {
            _isoFocus += moveDir * (moveSpeed * 1.6f * Time.deltaTime);
            _isoFocus.x = Mathf.Clamp(_isoFocus.x, -limit, limit);
            _isoFocus.z = Mathf.Clamp(_isoFocus.z, -limit, limit);
            return false;
        }

        float speedMult = _isAttacking ? 0.35f : 1f;
        _charLogicalPos += moveDir * (EffectiveMoveSpeed(characters[_currentIndex]) * speedMult * Time.deltaTime);
        _charLogicalPos.x = Mathf.Clamp(_charLogicalPos.x, -limit, limit);
        _charLogicalPos.z = Mathf.Clamp(_charLogicalPos.z, -limit, limit);
        _charLogicalPos.y = 0f;

        if (!autoRotate)
        {
            float targetYaw = Mathf.Atan2(moveDir.x, moveDir.z) * Mathf.Rad2Deg;
            _charLogicalYaw = Mathf.LerpAngle(_charLogicalYaw, targetYaw, turnSpeed * Time.deltaTime);
        }

        _isoFocus = _charLogicalPos;
        return true;
    }

    private void UpdateProceduralAnimation(bool isMoving)
    {
        if (characters.Count == 0) return;
        var active = characters[_currentIndex];
        if (active == null) return;

        float dt = Time.deltaTime;
        // Rigged characters animate their limbs with real clips; the whole-body
        // hop/tilt/squash below is only a stand-in for static meshes.
        Animator rigged = RiggedAnimator(active);

        // Smooth walk blend
        float targetWalk = isMoving ? 1f : 0f;
        _walkBlend = Mathf.MoveTowards(_walkBlend, targetWalk, dt * 8f);
        if (_walkBlend > 0.001f)
        {
            _walkPhase += dt * walkCycleSpeed * _walkBlend;
        }
        else
        {
            _walkPhase = 0f;
        }

        // Idle subtle breathing
        float breath = Mathf.Sin(Time.time * 2.4f) * 0.014f * (1f - _walkBlend);

        // Walk cycle: bouncy hop + side-to-side waddle + slight forward lean + stride twist
        float sinW = Mathf.Sin(_walkPhase);
        float hop = Mathf.Abs(sinW) * walkBobHeight * _walkBlend;
        float rollZ = sinW * walkTiltAngle * _walkBlend;
        float pitchX = walkForwardLean * _walkBlend;
        float strideYaw = Mathf.Cos(_walkPhase) * 6f * _walkBlend;
        float walkSquashY = (Mathf.Abs(sinW) - 0.5f) * 0.06f * _walkBlend;

        // Attack cycle (3-phase: windup -> strike lunge -> recover)
        float atkLunge = 0f;
        float atkPitch = 0f;
        float atkYaw = 0f;
        float atkRoll = 0f;
        float atkHop = 0f;
        float atkStretchY = 0f;
        float atkStretchZ = 0f;
        float slashAlpha = 0f;
        float slashProgress = 0f;

        float swingDir = _attackCombo == 0 ? 1f : -1f;

        if (_isAttacking)
        {
            _attackTimer += dt;
            float duration = rigged != null && _attackClipLength > 0f ? _attackClipLength : attackDuration;
            float t = _attackTimer / Mathf.Max(0.1f, duration);

            if (t >= 1f)
            {
                _isAttacking = false;
                _attackTimer = 0f;
            }
            else if (t < 0.25f)
            {
                // Phase 1: Wind-up (pull back, twist, crouch slightly)
                float p = t / 0.25f;
                float ease = p * p;
                atkLunge = -0.18f * ease;
                atkPitch = -14f * ease;
                atkYaw = -32f * swingDir * ease;
                atkRoll = -10f * swingDir * ease;
                atkStretchY = -0.07f * ease;
            }
            else if (t < 0.58f)
            {
                // Phase 2: Fast forward strike + whip twist + slash VFX
                float p = (t - 0.25f) / 0.33f;
                float snap = 1f - Mathf.Pow(1f - p, 3f);
                atkLunge = Mathf.Lerp(-0.18f, attackLungeDistance, snap);
                atkPitch = Mathf.Lerp(-14f, 24f, snap);
                atkYaw = Mathf.Lerp(-32f, 44f, snap) * swingDir;
                atkRoll = Mathf.Lerp(-10f, 14f, snap) * swingDir;
                atkHop = Mathf.Sin(p * Mathf.PI) * 0.14f;
                atkStretchY = 0.06f * Mathf.Sin(p * Mathf.PI);
                atkStretchZ = 0.10f * Mathf.Sin(p * Mathf.PI);

                slashProgress = p;
                slashAlpha = Mathf.Sin(p * Mathf.PI);
            }
            else
            {
                // Phase 3: Follow-through and smooth recovery
                float p = (t - 0.58f) / 0.42f;
                float smooth = 1f - (1f - p) * (1f - p);
                atkLunge = Mathf.Lerp(attackLungeDistance, 0f, smooth);
                atkPitch = Mathf.Lerp(24f, 0f, smooth);
                atkYaw = Mathf.Lerp(44f, 0f, smooth) * swingDir;
                atkRoll = Mathf.Lerp(14f, 0f, smooth) * swingDir;
                slashProgress = 1f;
                slashAlpha = Mathf.Max(0f, (1f - p * 3f) * 0.4f);
            }
        }

        if (rigged != null)
        {
            // Limbs come from the clips: keep position, facing and a small lunge only.
            breath = walkSquashY = hop = rollZ = pitchX = strideYaw = 0f;
            atkPitch = atkYaw = atkRoll = atkHop = atkStretchY = atkStretchZ = 0f;
            atkLunge *= 0.4f;
        }

        // Apply combined logical + procedural transform
        Quaternion baseRot = Quaternion.Euler(0f, _charLogicalYaw, 0f);
        Vector3 forward = baseRot * Vector3.forward;

        active.transform.position = _charLogicalPos + forward * atkLunge + Vector3.up * (hop + atkHop);
        active.transform.rotation = baseRot * Quaternion.Euler(pitchX + atkPitch, strideYaw + atkYaw, rollZ + atkRoll);

        float sy = 1f + breath + walkSquashY + atkStretchY;
        float sx = 1f - (breath + walkSquashY + atkStretchY) * 0.45f;
        float sz = sx + atkStretchZ;
        active.transform.localScale = new Vector3(_charBaseScale.x * sx, _charBaseScale.y * sy, _charBaseScale.z * sz);

        // Update optional Animator speed parameter if a rigged character is ever loaded
        if (rigged != null)
        {
            _gait = Mathf.MoveTowards(_gait, TargetGait(), gaitBlendSpeed * dt);
            rigged.SetFloat("Speed", _walkBlend);
            rigged.SetFloat("Gait", _gait);
            rigged.SetFloat("WalkSpeed", WalkClipRate(active));
        }

        UpdateSlashArcVfx(slashAlpha, slashProgress, swingDir, baseRot);
    }

    private void CreateSlashArcVfx()
    {
        _slashArcGo = new GameObject("AttackSlashVFX");
        _slashArcGo.SetActive(false);

        var mf = _slashArcGo.AddComponent<MeshFilter>();
        var mr = _slashArcGo.AddComponent<MeshRenderer>();

        // Build a flat crescent arc mesh on the XZ plane
        int segs = 18;
        float innerR = 0.55f;
        float outerR = 1.35f;
        float arcDeg = 130f;

        var verts = new Vector3[(segs + 1) * 2];
        var uvs = new Vector2[verts.Length];
        var tris = new int[segs * 6];

        for (int i = 0; i <= segs; i++)
        {
            float frac = (float)i / segs;
            float angle = Mathf.Lerp(-arcDeg * 0.5f, arcDeg * 0.5f, frac) * Mathf.Deg2Rad;
            // Taper width at both ends into a sharp crescent
            float taper = Mathf.Sin(frac * Mathf.PI);
            float rIn = Mathf.Lerp(outerR, innerR, taper);

            float sx = Mathf.Sin(angle);
            float cz = Mathf.Cos(angle);

            verts[i * 2] = new Vector3(sx * rIn, 0f, cz * rIn);
            verts[i * 2 + 1] = new Vector3(sx * outerR, 0f, cz * outerR);
            uvs[i * 2] = new Vector2(frac, 0f);
            uvs[i * 2 + 1] = new Vector2(frac, 1f);

            if (i < segs)
            {
                int t = i * 6;
                int v0 = i * 2;
                tris[t] = v0;
                tris[t + 1] = v0 + 1;
                tris[t + 2] = v0 + 3;
                tris[t + 3] = v0;
                tris[t + 4] = v0 + 3;
                tris[t + 5] = v0 + 2;
            }
        }

        var mesh = new Mesh { name = "SlashArcMesh" };
        mesh.vertices = verts;
        mesh.uv = uvs;
        mesh.triangles = tris;
        mesh.RecalculateNormals();
        mf.sharedMesh = mesh;

        Shader shader = Shader.Find("Sprites/Default");
        if (shader == null) shader = Shader.Find("Unlit/Color");
        _slashArcMat = new Material(shader);
        _slashArcMat.color = new Color(1f, 0.92f, 0.55f, 0.85f);
        mr.sharedMaterial = _slashArcMat;
        mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
        mr.receiveShadows = false;
    }

    private void UpdateSlashArcVfx(float alpha, float progress, float swingDir, Quaternion baseRot)
    {
        if (_slashArcGo == null) return;
        if (alpha <= 0.01f)
        {
            if (_slashArcGo.activeSelf) _slashArcGo.SetActive(false);
            return;
        }

        if (!_slashArcGo.activeSelf) _slashArcGo.SetActive(true);
        float height = Mathf.Max(0.75f, _cachedHeight * 0.52f);
        float sweepAngle = Mathf.Lerp(-35f, 35f, progress) * swingDir;
        float scale = Mathf.Lerp(0.75f, 1.15f, progress) * Mathf.Clamp(_cachedHeight / 1.6f, 0.65f, 1.4f);

        _slashArcGo.transform.position = _charLogicalPos + Vector3.up * height;
        _slashArcGo.transform.rotation = baseRot * Quaternion.Euler(8f, sweepAngle, 12f * swingDir);
        _slashArcGo.transform.localScale = new Vector3(scale * swingDir, scale, scale);

        if (_slashArcMat != null)
        {
            _slashArcMat.color = new Color(1f, 0.92f, 0.52f, alpha * 0.88f);
        }
    }

    private void HandleIsometricCamera()
    {
        if (orbitCamera == null) return;

        bool overHud = Input.mousePosition.x < 305 && Input.mousePosition.y > Screen.height - 340;
        if (!overHud)
        {
            float scroll = Input.GetAxis("Mouse ScrollWheel");
            if (Mathf.Abs(scroll) > 0.0001f)
            {
                isoOrthoSize = Mathf.Clamp(isoOrthoSize - scroll * 4f, minOrthoSize, maxOrthoSize);
                orbitCamera.orthographicSize = isoOrthoSize;
            }

            if (Input.GetMouseButton(1) || Input.GetMouseButton(2))
            {
                Vector3 camRight = orbitCamera.transform.right; camRight.y = 0f; camRight.Normalize();
                Vector3 camFwd = orbitCamera.transform.forward; camFwd.y = 0f; camFwd.Normalize();
                float dragScale = isoOrthoSize * 0.06f;
                _isoFocus -= camRight * (Input.GetAxis("Mouse X") * dragScale);
                _isoFocus -= camFwd * (Input.GetAxis("Mouse Y") * dragScale);
            }
        }

        if (!lineupMode && !Input.GetMouseButton(1) && !Input.GetMouseButton(2))
        {
            _isoFocus = Vector3.Lerp(_isoFocus, _charLogicalPos, 10f * Time.deltaTime);
        }

        Vector3 clamped = ClampIsoFocus(_isoFocus);
        Quaternion rot = Quaternion.Euler(isoPitch, isoYaw, 0f);
        orbitCamera.transform.rotation = rot;
        orbitCamera.transform.position = clamped + rot * (Vector3.back * isoDistance);
    }

    private Vector3 ClampIsoFocus(Vector3 p)
    {
        if (orbitCamera == null || !orbitCamera.orthographic) return p;
        Vector3 fwd = Quaternion.Euler(isoPitch, isoYaw, 0f) * Vector3.forward;
        float sinPitch = -fwd.y;
        if (sinPitch < 0.05f) return p;

        Vector3 f = new Vector3(fwd.x, 0f, fwd.z).normalized;
        Vector3 r = Quaternion.Euler(isoPitch, isoYaw, 0f) * Vector3.right;
        r.y = 0f; r.Normalize();

        float a = orbitCamera.orthographicSize * orbitCamera.aspect;
        float b = orbitCamera.orthographicSize / sinPitch;

        float limX = Mathf.Max(0f, mapHalfSize - (a * Mathf.Abs(r.x) + b * Mathf.Abs(f.x)));
        float limZ = Mathf.Max(0f, mapHalfSize - (a * Mathf.Abs(r.z) + b * Mathf.Abs(f.z)));
        p.x = Mathf.Clamp(p.x, -limX, limX);
        p.z = Mathf.Clamp(p.z, -limZ, limZ);
        p.y = 0f;
        return p;
    }

    private void HandleOrbitMouse()
    {
        if (Input.mousePosition.x < 305 && Input.mousePosition.y > Screen.height - 340)
            return;

        if (Input.GetMouseButton(0))
        {
            _yaw += Input.GetAxis("Mouse X") * orbitSpeed * Time.deltaTime;
            _pitch -= Input.GetAxis("Mouse Y") * orbitSpeed * Time.deltaTime;
            _pitch = Mathf.Clamp(_pitch, -20f, 80f);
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

    private void UpdateOrbitCameraTransform()
    {
        if (orbitCamera == null) return;
        Quaternion rot = Quaternion.Euler(_pitch, _yaw, 0f);
        Vector3 dir = rot * Vector3.back;
        orbitCamera.transform.position = _targetOffset + dir * _distance;
        orbitCamera.transform.LookAt(_targetOffset);
    }

    public void ApplyCameraMode(bool resetFocus)
    {
        if (orbitCamera == null) return;
        if (isometricMode)
        {
            orbitCamera.orthographic = true;
            orbitCamera.orthographicSize = isoOrthoSize;
            orbitCamera.nearClipPlane = -50f;
            orbitCamera.farClipPlane = 100f;
            if (resetFocus)
            {
                _isoFocus = lineupMode ? Vector3.zero : _charLogicalPos;
            }
            HandleIsometricCamera();
        }
        else
        {
            orbitCamera.orthographic = false;
            orbitCamera.fieldOfView = 38f;
            orbitCamera.nearClipPlane = 0.05f;
            orbitCamera.farClipPlane = 200f;
            if (resetFocus) FrameOrbitCurrent();
            UpdateOrbitCameraTransform();
        }
    }

    public void ResetView()
    {
        isoOrthoSize = 6f;
        _charLogicalPos = Vector3.zero;
        _charLogicalYaw = 0f;
        _isAttacking = false;
        _walkBlend = 0f;
        if (_slashArcGo != null) _slashArcGo.SetActive(false);
        if (!lineupMode && characters.Count > 0 && characters[_currentIndex] != null)
        {
            characters[_currentIndex].transform.position = Vector3.zero;
            characters[_currentIndex].transform.rotation = Quaternion.identity;
            characters[_currentIndex].transform.localScale = _charBaseScale;
        }
        _isoFocus = Vector3.zero;
        ApplyCameraMode(true);
    }

    public void SelectCharacter(int index)
    {
        if (characters.Count == 0) return;

        // Restore outgoing character scale cleanly
        if (!lineupMode && characters[_currentIndex] != null)
        {
            characters[_currentIndex].transform.localScale = _charBaseScale;
        }

        _currentIndex = ((index % characters.Count) + characters.Count) % characters.Count;
        lineupMode = false;
        _isAttacking = false;
        if (_slashArcGo != null) _slashArcGo.SetActive(false);
        ApplyMode();

        if (characters[_currentIndex] != null)
        {
            characters[_currentIndex].transform.position = _charLogicalPos;
            characters[_currentIndex].transform.rotation = Quaternion.Euler(0f, _charLogicalYaw, 0f);
        }
        _isoFocus = _charLogicalPos;
        if (!isometricMode) FrameOrbitCurrent();
    }

    public void ToggleLineup()
    {
        if (!lineupMode && characters.Count > 0 && characters[_currentIndex] != null)
        {
            characters[_currentIndex].transform.localScale = _charBaseScale;
        }
        lineupMode = !lineupMode;
        _isAttacking = false;
        if (_slashArcGo != null) _slashArcGo.SetActive(false);
        ApplyMode();
        _isoFocus = Vector3.zero;
        if (!isometricMode) FrameOrbitCurrent();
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
                    _charBaseScale = c.transform.localScale;
                    c.transform.position = _charLogicalPos;
                    c.transform.rotation = Quaternion.Euler(0f, _charLogicalYaw, 0f);
                }
            }
        }

        UpdateStats();
    }

    private void FrameOrbitCurrent()
    {
        _yaw = 180f;
        _pitch = 14f;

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
                if (!hasAny) { combined = r.bounds; hasAny = true; }
                else combined.Encapsulate(r.bounds);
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
        // GetIndexCount works without Read/Write enabled (mesh.triangles does not,
        // and logs "Not allowed to access triangles" for imported FBX meshes).
        foreach (var mf in go.GetComponentsInChildren<MeshFilter>())
            tris += IndexTriangles(mf.sharedMesh);
        foreach (var smr in go.GetComponentsInChildren<SkinnedMeshRenderer>())
            tris += IndexTriangles(smr.sharedMesh);
        return tris;
    }

    private static int IndexTriangles(Mesh mesh)
    {
        if (mesh == null) return 0;
        long indices = 0;
        for (int i = 0; i < mesh.subMeshCount; i++) indices += mesh.GetIndexCount(i);
        return (int)(indices / 3);
    }

    public void CycleLighting()
    {
        _lightingPreset = (_lightingPreset + 1) % _lightingNames.Length;
        switch (_lightingPreset)
        {
            case 0: // Daylight Iso
                if (keyLight != null) { keyLight.intensity = 1.2f; keyLight.color = new Color(1f, 0.97f, 0.91f); }
                if (fillLight != null) { fillLight.intensity = 0.45f; fillLight.color = new Color(0.85f, 0.92f, 1f); }
                if (rimLight != null) { rimLight.intensity = 0.45f; rimLight.color = new Color(1f, 0.95f, 0.88f); }
                RenderSettings.ambientIntensity = 0.9f;
                break;
            case 1: // Bright Flat
                if (keyLight != null) { keyLight.intensity = 0.9f; keyLight.color = Color.white; }
                if (fillLight != null) { fillLight.intensity = 0.75f; fillLight.color = Color.white; }
                if (rimLight != null) { rimLight.intensity = 0.35f; rimLight.color = Color.white; }
                RenderSettings.ambientIntensity = 1.2f;
                break;
            case 2: // Dramatic Rim
                if (keyLight != null) { keyLight.intensity = 1.5f; keyLight.color = new Color(1f, 0.90f, 0.78f); }
                if (fillLight != null) { fillLight.intensity = 0.2f; fillLight.color = new Color(0.6f, 0.75f, 1f); }
                if (rimLight != null) { rimLight.intensity = 1.2f; rimLight.color = new Color(0.75f, 0.88f, 1f); }
                RenderSettings.ambientIntensity = 0.4f;
                break;
        }
    }

    private void OnGUI()
    {
        GUILayout.BeginArea(new Rect(14, 14, 290, 325), GUI.skin.box);

        GUILayout.Label("<b>wam3dgen Isometric Playground (40x40m)</b>");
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
            if (GUILayout.Button("< Prev (Q)")) SelectCharacter(_currentIndex - 1);
            if (GUILayout.Button("Next (E) >")) SelectCharacter(_currentIndex + 1);
            GUILayout.EndHorizontal();

            if (GUILayout.Button("Attack (Space)")) TriggerAttack();

            GUILayout.BeginHorizontal();
            if (GUILayout.Button(lineupMode ? "Single View (L)" : "Lineup View (L)")) ToggleLineup();
            if (GUILayout.Button(autoRotate ? "Stop Spin (V)" : "Turntable (V)")) autoRotate = !autoRotate;
            GUILayout.EndHorizontal();

            if (GUILayout.Button(isometricMode ? "Cam: Isometric (C)" : "Cam: Free Orbit (C)"))
            {
                isometricMode = !isometricMode;
                ApplyCameraMode(true);
            }

            if (GUILayout.Button($"Light: {_lightingNames[_lightingPreset]} (T)")) CycleLighting();
            if (GUILayout.Button("Reset Position / Cam (R)")) ResetView();
        }

        GUILayout.Space(6);
        GUILayout.Label(isometricMode
            ? "WASD: Run | Shift: Sprint | Ctrl: Walk | Space: Attack | Scroll: Zoom"
            : "LMB: Orbit | Space: Attack | Scroll: Zoom");
        GUILayout.EndArea();
    }
}
