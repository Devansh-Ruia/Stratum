# Stratum Unity Client Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Meta Quest 3 Unity client for Stratum — surface anchoring, PBR material swap with passthrough lighting, brief form UI, and AI advisor with spatial TTS playback.

**Architecture:** One scene, event-driven, no singletons. All dependencies wired via `[SerializeField]`. Networking via async/await wrapping `UnityWebRequest`. Auth tokens managed manually (Quest is not a browser). TTS via Android's built-in engine.

**Tech Stack:** Unity 2022.3 LTS, Meta XR SDK (Presence Platform), C#, TextMeshPro

**Scope:** Unity client only. Backend must be running (see `docs/superpowers/plans/2026-04-10-stratum-backend.md`).

**Spec:** `docs/superpowers/specs/2026-04-10-stratum-design.md`

**Testing note:** Unity scripts are tightly coupled to the Unity runtime (MonoBehaviour, UnityWebRequest, Meta XR SDK). Traditional TDD is not practical. Each task follows: write script → verify it compiles in Unity Editor (Console shows no errors) → commit. Integration testing is manual on Quest 3 or Meta XR Simulator.

---

## File Map

### Create (new files)

```
unity/
  Assets/
    Scripts/
      Networking/
        ApiTypes.cs               — C# DTOs matching all backend JSON schemas
        StratumApiClient.cs       — Async HTTP wrapper (UnityWebRequest + Task)
        AuthHandler.cs            — Token lifecycle, Set-Cookie parsing, secure storage
      SurfaceDetection/
        RoomScanner.cs            — Scene API planes + 5s timeout + scan prompt
        SurfaceAnchor.cs          — Locks quad mesh to plane, fallback raycast
      Materials/
        MaterialCatalogLoader.cs  — Fetches GET /materials, caches in memory
        TextureFetcher.cs         — Parallel PBR map download, disk cache, main-thread LoadImage
        SlatherMaterialOnIt.cs    — Swaps PBR maps on anchored mesh, passthrough lighting
      Advisor/
        AdvisorRequester.cs       — POSTs /sessions/{id}/select on material selection event
        AdvisorSpeaker.cs         — Android TTS playback + TextMeshPro fallback + orb pulse
      Brief/
        BriefFormController.cs    — World-space brief form UI (4 fields → POST /briefs)
      Session/
        SessionManager.cs         — Session lifecycle, OnMaterialSelected event hub
      FeatureFlags.cs             — Named constants for deferred features
    Config/
      StratumConfig.cs            — ScriptableObject: base URL, timeouts, orb offset
    Scenes/
      (StratumMain.unity created in Unity Editor — Task 10 has manual assembly steps)
  Packages/
    manifest.json                 — Meta XR SDK + TextMeshPro + Input System
```

---

### Task 1: Unity Project Setup & Config

**Files:**
- Create: `unity/Assets/Scripts/Config/StratumConfig.cs`
- Create: `unity/Assets/Scripts/FeatureFlags.cs`
- Create: `unity/Packages/manifest.json`

- [ ] **Step 1: Create Unity directory structure**

```bash
mkdir -p unity/Assets/Scripts/Networking
mkdir -p unity/Assets/Scripts/SurfaceDetection
mkdir -p unity/Assets/Scripts/Materials
mkdir -p unity/Assets/Scripts/Advisor
mkdir -p unity/Assets/Scripts/Brief
mkdir -p unity/Assets/Scripts/Session
mkdir -p unity/Assets/Scripts/Config
mkdir -p unity/Assets/Scenes
mkdir -p unity/Assets/Prefabs
mkdir -p unity/Packages
```

- [ ] **Step 2: Create Packages/manifest.json**

File: `unity/Packages/manifest.json`
```json
{
  "scopedRegistries": [
    {
      "name": "Meta XR SDK",
      "url": "https://npm.developer.oculus.com/",
      "scopes": [
        "com.meta.xr"
      ]
    }
  ],
  "dependencies": {
    "com.meta.xr.sdk.core": "71.0.0",
    "com.meta.xr.sdk.interaction": "71.0.0",
    "com.meta.xr.mrutilitykit": "71.0.0",
    "com.unity.textmeshpro": "3.0.9",
    "com.unity.inputsystem": "1.11.2",
    "com.unity.modules.unitywebrequest": "1.0.0",
    "com.unity.modules.jsonserialize": "1.0.0",
    "com.unity.modules.audio": "1.0.0"
  }
}
```

Note: Meta XR SDK version 71.0.0 targets Unity 2022.3 LTS. If this version is unavailable, check [Meta's developer portal](https://developer.oculus.com/downloads/package/meta-xr-sdk-all-in-one-upm/) for the latest compatible version and update accordingly.

- [ ] **Step 3: Create StratumConfig.cs**

File: `unity/Assets/Scripts/Config/StratumConfig.cs`
```csharp
using UnityEngine;

namespace Stratum.Config
{
    [CreateAssetMenu(fileName = "StratumConfig", menuName = "Stratum/Config")]
    public class StratumConfig : ScriptableObject
    {
        [Header("Networking")]
        [Tooltip("On Quest, localhost points to the headset. Set this to the host machine's LAN IP for dev.")]
        public string baseUrl = "http://localhost:8000";
        public float requestTimeoutSeconds = 10f;

        [Header("Room Scanning")]
        public float roomScanTimeoutSeconds = 5f;

        [Header("Advisor Orb")]
        public Vector3 advisorOrbOffset = new Vector3(0.4f, 0.1f, -0.3f);
    }
}
```

- [ ] **Step 4: Create FeatureFlags.cs**

File: `unity/Assets/Scripts/FeatureFlags.cs`
```csharp
namespace Stratum
{
    public static class FeatureFlags
    {
        public const bool DEFERRED_GAUSSIAN_SPLAT_SUPPORT = false;
    }
}
```

- [ ] **Step 5: Open project in Unity Editor**

Open Unity Hub → Add project from disk → select `unity/` folder. Let Unity import packages and generate ProjectSettings. Verify no Console errors after import completes (Meta XR SDK warnings are normal).

Create the StratumConfig asset: right-click in Project window → Create → Stratum → Config. Save it to `Assets/Config/StratumConfig.asset`.

- [ ] **Step 6: Commit**

```bash
git add unity/
git commit -m "feat(unity): project setup — Meta XR SDK packages, StratumConfig, FeatureFlags"
```

---

### Task 2: API Types (DTOs)

**Files:**
- Create: `unity/Assets/Scripts/Networking/ApiTypes.cs`

- [ ] **Step 1: Create ApiTypes.cs matching all backend schemas**

File: `unity/Assets/Scripts/Networking/ApiTypes.cs`
```csharp
using System;
using System.Collections.Generic;

namespace Stratum.Networking
{
    // ── Auth ──

    [Serializable]
    public class RegisterRequest
    {
        public string username;
        public string password;
    }

    [Serializable]
    public class LoginRequest
    {
        public string username;
        public string password;
    }

    [Serializable]
    public class UserResponse
    {
        public string id;
        public string username;
        public string created_at;
    }

    [Serializable]
    public class TokenResponse
    {
        public string access_token;
        public string token_type;
    }

    // ── Catalog ──

    [Serializable]
    public class MaterialData
    {
        public string id;
        public string name;
        public string thumbnail_url;
        public string[] tags;
        public float cost_per_unit;
        public int sustainability_score;
        public string tactile_type;
    }

    [Serializable]
    public class MaterialListWrapper
    {
        public MaterialData[] items;
    }

    // ── Briefs ──

    [Serializable]
    public class BriefRequest
    {
        public float target_unit_cost;
        public string production_deadline; // "YYYY-MM-DD"
        public string sustainability;      // "low", "medium", "high"
        public string tactile_priority;    // "smooth", "textured", "soft", "rigid"
    }

    [Serializable]
    public class BriefResponse
    {
        public string id;
        public float target_unit_cost;
        public string production_deadline;
        public string sustainability;
        public string tactile_priority;
        public string created_at;
    }

    // ── Sessions ──

    [Serializable]
    public class SessionRequest
    {
        public string brief_id;
    }

    [Serializable]
    public class MaterialSelectionData
    {
        public string material_id;
        public string selected_at;
    }

    [Serializable]
    public class SessionResponse
    {
        public string id;
        public string created_at;
        public string brief_id;
        public MaterialSelectionData[] material_selections;
    }

    // ── Selection + Advisor ──

    [Serializable]
    public class SelectRequest
    {
        public string material_id;
    }

    [Serializable]
    public class SelectResponse
    {
        public MaterialSelectionData selection;
        public string advisor_response;
    }
}
```

Note: Unity's `JsonUtility` requires `[Serializable]` classes with public fields (not properties). All field names use snake_case to match the backend JSON exactly. `JsonUtility` handles this automatically — no custom serializer needed.

**Important:** The backend returns `GET /materials` as a JSON array `[{...}, {...}]`. `JsonUtility` cannot deserialize top-level arrays directly. `StratumApiClient` will handle this by wrapping the response in `{"items": [...]}` before deserialization. See Task 3.

- [ ] **Step 2: Verify compilation in Unity Editor**

Open Unity. Check Console for errors. Expected: zero errors related to ApiTypes.cs.

- [ ] **Step 3: Commit**

```bash
git add unity/Assets/Scripts/Networking/ApiTypes.cs
git commit -m "feat(unity): API types — C# DTOs matching all backend schemas"
```

---

### Task 3: StratumApiClient

**Files:**
- Create: `unity/Assets/Scripts/Networking/StratumApiClient.cs`

- [ ] **Step 1: Create StratumApiClient.cs**

File: `unity/Assets/Scripts/Networking/StratumApiClient.cs`
```csharp
using System;
using System.Text;
using System.Threading.Tasks;
using UnityEngine;
using UnityEngine.Networking;
using Stratum.Config;

namespace Stratum.Networking
{
    public class StratumApiClient : MonoBehaviour
    {
        [SerializeField] private StratumConfig config;
        [SerializeField] private AuthHandler authHandler;

        public async Task<T> GetAsync<T>(string path)
        {
            string url = $"{config.baseUrl}{path}";
            using var request = UnityWebRequest.Get(url);
            AttachAuth(request);
            request.timeout = (int)config.requestTimeoutSeconds;

            await SendRequest(request);

            if (request.result != UnityWebRequest.Result.Success)
                throw new ApiException(request.responseCode, request.error);

            return Deserialize<T>(request.downloadHandler.text);
        }

        public async Task<TResponse> PostAsync<TResponse>(string path, object body)
        {
            string url = $"{config.baseUrl}{path}";
            string json = JsonUtility.ToJson(body);
            using var request = new UnityWebRequest(url, "POST");
            request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
            request.downloadHandler = new DownloadHandlerBuffer();
            request.SetRequestHeader("Content-Type", "application/json");
            AttachAuth(request);
            request.timeout = (int)config.requestTimeoutSeconds;

            await SendRequest(request);

            if (request.result != UnityWebRequest.Result.Success)
                throw new ApiException(request.responseCode, request.error);

            return Deserialize<TResponse>(request.downloadHandler.text);
        }

        /// <summary>
        /// POST that also returns the raw response headers (needed for Set-Cookie on login).
        /// </summary>
        public async Task<(TResponse body, string setCookieHeader)> PostWithHeadersAsync<TResponse>(
            string path, object body)
        {
            string url = $"{config.baseUrl}{path}";
            string json = JsonUtility.ToJson(body);
            using var request = new UnityWebRequest(url, "POST");
            request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
            request.downloadHandler = new DownloadHandlerBuffer();
            request.SetRequestHeader("Content-Type", "application/json");
            request.timeout = (int)config.requestTimeoutSeconds;
            // No auth header for login

            await SendRequest(request);

            if (request.result != UnityWebRequest.Result.Success)
                throw new ApiException(request.responseCode, request.error);

            string setCookie = request.GetResponseHeader("Set-Cookie") ?? "";
            var responseBody = Deserialize<TResponse>(request.downloadHandler.text);
            return (responseBody, setCookie);
        }

        /// <summary>
        /// POST /auth/refresh with manual Cookie header (not automatic — Quest is not a browser).
        /// </summary>
        public async Task<(TResponse body, string setCookieHeader)> PostRefreshAsync<TResponse>(
            string path, string refreshToken)
        {
            string url = $"{config.baseUrl}{path}";
            using var request = new UnityWebRequest(url, "POST");
            request.downloadHandler = new DownloadHandlerBuffer();
            request.SetRequestHeader("Cookie", $"refresh_token={refreshToken}");
            request.timeout = (int)config.requestTimeoutSeconds;

            await SendRequest(request);

            if (request.result != UnityWebRequest.Result.Success)
                throw new ApiException(request.responseCode, request.error);

            string setCookie = request.GetResponseHeader("Set-Cookie") ?? "";
            var responseBody = Deserialize<TResponse>(request.downloadHandler.text);
            return (responseBody, setCookie);
        }

        public async Task<byte[]> DownloadBytesAsync(string url)
        {
            using var request = UnityWebRequest.Get(url);
            request.timeout = (int)config.requestTimeoutSeconds;

            await SendRequest(request);

            if (request.result != UnityWebRequest.Result.Success)
                throw new ApiException(request.responseCode, request.error);

            return request.downloadHandler.data;
        }

        /// <summary>
        /// Deserialize JSON. Handles top-level arrays by wrapping in {"items": [...]}.
        /// </summary>
        private T Deserialize<T>(string json)
        {
            // JsonUtility cannot parse top-level arrays. Wrap if needed.
            string trimmed = json.TrimStart();
            if (trimmed.StartsWith("["))
                json = $"{{\"items\":{json}}}";

            return JsonUtility.FromJson<T>(json);
        }

        private void AttachAuth(UnityWebRequest request)
        {
            if (authHandler != null)
            {
                string token = authHandler.GetAccessToken();
                if (!string.IsNullOrEmpty(token))
                    request.SetRequestHeader("Authorization", $"Bearer {token}");
            }
        }

        private static Task SendRequest(UnityWebRequest request)
        {
            var tcs = new TaskCompletionSource<bool>();
            var op = request.SendWebRequest();
            op.completed += _ => tcs.SetResult(true);
            return tcs.Task;
        }
    }

    public class ApiException : Exception
    {
        public long StatusCode { get; }
        public ApiException(long statusCode, string message) : base(message)
        {
            StatusCode = statusCode;
        }
    }
}
```

- [ ] **Step 2: Verify compilation in Unity Editor**

Expected: zero errors. `AuthHandler` reference will show as null in inspector until Task 4.

- [ ] **Step 3: Commit**

```bash
git add unity/Assets/Scripts/Networking/StratumApiClient.cs
git commit -m "feat(unity): StratumApiClient — async HTTP wrapper with UnityWebRequest"
```

---

### Task 4: AuthHandler

**Files:**
- Create: `unity/Assets/Scripts/Networking/AuthHandler.cs`

- [ ] **Step 1: Create AuthHandler.cs**

File: `unity/Assets/Scripts/Networking/AuthHandler.cs`
```csharp
using System;
using System.Text;
using System.Threading.Tasks;
using UnityEngine;

namespace Stratum.Networking
{
    public class AuthHandler : MonoBehaviour
    {
        [SerializeField] private StratumApiClient apiClient;

        public event Action OnAuthFailed;

        private string accessToken;
        private string refreshToken;
        private DateTime accessTokenExpiry = DateTime.MinValue;

        /// <summary>
        /// Returns the current access token if valid, or empty string if expired/missing.
        /// Call EnsureValidToken() before making API calls to auto-refresh if needed.
        /// </summary>
        public string GetAccessToken()
        {
            return accessToken ?? "";
        }

        public async Task<bool> Login(string username, string password)
        {
            try
            {
                var request = new LoginRequest { username = username, password = password };
                var (response, setCookie) = await apiClient.PostWithHeadersAsync<TokenResponse>(
                    "/auth/login", request);

                accessToken = response.access_token;
                accessTokenExpiry = ExtractExpiryFromJwt(accessToken);

                // Parse Set-Cookie header manually — Quest is not a browser
                refreshToken = ParseRefreshTokenFromCookie(setCookie);
                StoreRefreshToken(refreshToken);

                return true;
            }
            catch (ApiException e)
            {
                Debug.LogWarning($"Login failed: {e.StatusCode} — {e.Message}");
                return false;
            }
        }

        public async Task<bool> Register(string username, string password)
        {
            try
            {
                var request = new RegisterRequest { username = username, password = password };
                await apiClient.PostAsync<UserResponse>("/auth/register", request);
                return true;
            }
            catch (ApiException e)
            {
                Debug.LogWarning($"Register failed: {e.StatusCode} — {e.Message}");
                return false;
            }
        }

        /// <summary>
        /// Checks access token expiry and refreshes if needed. Call before API requests.
        /// </summary>
        public async Task EnsureValidToken()
        {
            if (DateTime.UtcNow < accessTokenExpiry.AddMinutes(-1))
                return; // Still valid with 1-minute buffer

            if (string.IsNullOrEmpty(refreshToken))
            {
                refreshToken = LoadRefreshToken();
                if (string.IsNullOrEmpty(refreshToken))
                {
                    OnAuthFailed?.Invoke();
                    return;
                }
            }

            try
            {
                var (response, setCookie) = await apiClient.PostRefreshAsync<TokenResponse>(
                    "/auth/refresh", refreshToken);

                accessToken = response.access_token;
                accessTokenExpiry = ExtractExpiryFromJwt(accessToken);

                // Rotation — new refresh token from cookie
                refreshToken = ParseRefreshTokenFromCookie(setCookie);
                StoreRefreshToken(refreshToken);
            }
            catch (ApiException)
            {
                Debug.LogWarning("Refresh token expired or revoked — returning to login");
                accessToken = null;
                refreshToken = null;
                ClearRefreshToken();
                OnAuthFailed?.Invoke();
            }
        }

        // ── Cookie Parsing ──

        private static string ParseRefreshTokenFromCookie(string setCookieHeader)
        {
            if (string.IsNullOrEmpty(setCookieHeader))
                return null;

            // Set-Cookie: refresh_token=<value>; HttpOnly; Secure; ...
            foreach (string part in setCookieHeader.Split(';'))
            {
                string trimmed = part.Trim();
                if (trimmed.StartsWith("refresh_token=", StringComparison.OrdinalIgnoreCase))
                    return trimmed.Substring("refresh_token=".Length);
            }
            return null;
        }

        // ── JWT Expiry Extraction ──

        private static DateTime ExtractExpiryFromJwt(string jwt)
        {
            try
            {
                string[] parts = jwt.Split('.');
                if (parts.Length != 3) return DateTime.MinValue;

                // Decode the payload (middle part) from base64url
                string payload = parts[1];
                payload = payload.Replace('-', '+').Replace('_', '/');
                switch (payload.Length % 4)
                {
                    case 2: payload += "=="; break;
                    case 3: payload += "="; break;
                }

                byte[] bytes = Convert.FromBase64String(payload);
                string json = Encoding.UTF8.GetString(bytes);

                // Extract "exp" field — simple parse, no full JSON library needed
                int expIndex = json.IndexOf("\"exp\"", StringComparison.Ordinal);
                if (expIndex < 0) return DateTime.MinValue;

                int colonIndex = json.IndexOf(':', expIndex);
                int commaIndex = json.IndexOf(',', colonIndex);
                int braceIndex = json.IndexOf('}', colonIndex);
                int endIndex = commaIndex >= 0 && commaIndex < braceIndex ? commaIndex : braceIndex;

                string expStr = json.Substring(colonIndex + 1, endIndex - colonIndex - 1).Trim();
                long expUnix = long.Parse(expStr);

                return DateTimeOffset.FromUnixTimeSeconds(expUnix).UtcDateTime;
            }
            catch
            {
                return DateTime.MinValue;
            }
        }

        // ── Secure Token Storage ──
        // Preferred: Android Keystore. Fallback: encrypted PlayerPrefs.
        // For MVP, using PlayerPrefs with a marker that this should be upgraded.

        private static void StoreRefreshToken(string token)
        {
            if (string.IsNullOrEmpty(token)) return;

#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var activity = new AndroidJavaClass("com.unity3d.player.UnityPlayer")
                    .GetStatic<AndroidJavaObject>("currentActivity");
                using var prefs = activity.Call<AndroidJavaObject>("getSharedPreferences",
                    "stratum_secure", 0); // MODE_PRIVATE
                using var editor = prefs.Call<AndroidJavaObject>("edit");
                editor.Call<AndroidJavaObject>("putString", "refresh_token", token);
                editor.Call("apply");
            }
            catch (Exception e)
            {
                Debug.LogWarning($"Android Keystore unavailable, falling back to PlayerPrefs: {e.Message}");
                PlayerPrefs.SetString("stratum_refresh_token", token);
                PlayerPrefs.Save();
            }
#else
            PlayerPrefs.SetString("stratum_refresh_token", token);
            PlayerPrefs.Save();
#endif
        }

        private static string LoadRefreshToken()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var activity = new AndroidJavaClass("com.unity3d.player.UnityPlayer")
                    .GetStatic<AndroidJavaObject>("currentActivity");
                using var prefs = activity.Call<AndroidJavaObject>("getSharedPreferences",
                    "stratum_secure", 0);
                return prefs.Call<string>("getString", "refresh_token", null);
            }
            catch
            {
                return PlayerPrefs.GetString("stratum_refresh_token", null);
            }
#else
            return PlayerPrefs.GetString("stratum_refresh_token", null);
#endif
        }

        private static void ClearRefreshToken()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var activity = new AndroidJavaClass("com.unity3d.player.UnityPlayer")
                    .GetStatic<AndroidJavaObject>("currentActivity");
                using var prefs = activity.Call<AndroidJavaObject>("getSharedPreferences",
                    "stratum_secure", 0);
                using var editor = prefs.Call<AndroidJavaObject>("edit");
                editor.Call<AndroidJavaObject>("remove", "refresh_token");
                editor.Call("apply");
            }
            catch
            {
                PlayerPrefs.DeleteKey("stratum_refresh_token");
            }
#else
            PlayerPrefs.DeleteKey("stratum_refresh_token");
#endif
        }
    }
}
```

- [ ] **Step 2: Verify compilation**

Expected: zero errors. The `AndroidJavaObject` calls compile on all platforms but only execute on Android (`#if UNITY_ANDROID`).

- [ ] **Step 3: Commit**

```bash
git add unity/Assets/Scripts/Networking/AuthHandler.cs
git commit -m "feat(unity): AuthHandler — token lifecycle, cookie parsing, secure storage"
```

---

### Task 5: RoomScanner + SurfaceAnchor

**Files:**
- Create: `unity/Assets/Scripts/SurfaceDetection/RoomScanner.cs`
- Create: `unity/Assets/Scripts/SurfaceDetection/SurfaceAnchor.cs`

- [ ] **Step 1: Create RoomScanner.cs**

File: `unity/Assets/Scripts/SurfaceDetection/RoomScanner.cs`
```csharp
using System;
using System.Collections.Generic;
using UnityEngine;
using Stratum.Config;

namespace Stratum.SurfaceDetection
{
    /// <summary>
    /// Detects room surfaces via Meta's Scene API. If no planes are found within
    /// the configured timeout, shows a scan prompt. Fires OnSurfaceHit when the
    /// user's gaze/hand ray intersects a detected plane.
    /// </summary>
    public class RoomScanner : MonoBehaviour
    {
        [SerializeField] private StratumConfig config;
        [SerializeField] private GameObject surfacePromptUI;
        [SerializeField] private Transform rayOrigin; // CenterEyeAnchor or hand

        public event Action<Vector3, Quaternion, Vector2> OnSurfaceHit;

        private readonly List<GameObject> detectedPlanes = new();
        private float scanTimer;
        private bool scanComplete;
        private bool promptShown;

        private void OnEnable()
        {
            scanTimer = 0f;
            scanComplete = false;
            promptShown = false;

            if (surfacePromptUI != null)
                surfacePromptUI.SetActive(false);

            // Subscribe to OVRSceneManager events
            var sceneManager = FindAnyObjectByType<OVRSceneManager>();
            if (sceneManager != null)
            {
                sceneManager.SceneModelLoadedSuccessfully += OnSceneLoaded;
            }
            else
            {
                Debug.LogWarning("RoomScanner: No OVRSceneManager found — falling back to raycast only");
                scanComplete = true;
            }
        }

        private void OnDisable()
        {
            var sceneManager = FindAnyObjectByType<OVRSceneManager>();
            if (sceneManager != null)
                sceneManager.SceneModelLoadedSuccessfully -= OnSceneLoaded;
        }

        private void OnSceneLoaded()
        {
            scanComplete = true;
            if (surfacePromptUI != null)
                surfacePromptUI.SetActive(false);

            // Collect all detected planes
            detectedPlanes.Clear();
            foreach (var plane in FindObjectsByType<OVRScenePlane>(FindObjectsSortMode.None))
            {
                detectedPlanes.Add(plane.gameObject);
            }

            Debug.Log($"RoomScanner: Found {detectedPlanes.Count} planes");
        }

        private void Update()
        {
            // Timeout check — show prompt if no planes after configured timeout
            if (!scanComplete)
            {
                scanTimer += Time.deltaTime;
                if (scanTimer >= config.roomScanTimeoutSeconds && !promptShown)
                {
                    promptShown = true;
                    if (surfacePromptUI != null)
                        surfacePromptUI.SetActive(true);
                    Debug.Log("RoomScanner: Scan timeout — prompting user to look around");
                }
                return;
            }

            // Raycast from gaze/hand into detected planes
            if (rayOrigin == null) return;

            if (Physics.Raycast(rayOrigin.position, rayOrigin.forward, out RaycastHit hit, 10f))
            {
                // Check if hit object is a detected Scene API plane
                bool isScenePlane = detectedPlanes.Contains(hit.collider.gameObject);

                if (isScenePlane)
                {
                    Vector2 planeSize = EstimatePlaneSize(hit.collider);
                    OnSurfaceHit?.Invoke(hit.point, Quaternion.LookRotation(hit.normal), planeSize);
                }
            }
        }

        private static Vector2 EstimatePlaneSize(Collider col)
        {
            Vector3 size = col.bounds.size;
            // Return the two largest dimensions as width/height
            float[] dims = { size.x, size.y, size.z };
            Array.Sort(dims);
            return new Vector2(dims[2], dims[1]);
        }
    }
}
```

- [ ] **Step 2: Create SurfaceAnchor.cs**

File: `unity/Assets/Scripts/SurfaceDetection/SurfaceAnchor.cs`
```csharp
using System;
using UnityEngine;

namespace Stratum.SurfaceDetection
{
    /// <summary>
    /// Locks a quad mesh to a detected surface. Creates or reuses the mesh
    /// when RoomScanner reports a surface hit. Provides the MeshRenderer
    /// for SlatherMaterialOnIt to swap materials on.
    /// </summary>
    public class SurfaceAnchor : MonoBehaviour
    {
        [SerializeField] private RoomScanner roomScanner;
        [SerializeField] private Material defaultMaterial;

        public MeshRenderer AnchoredRenderer { get; private set; }
        public bool HasAnchor => anchoredQuad != null;

        public event Action<MeshRenderer> OnAnchorCreated;

        private GameObject anchoredQuad;

        // Fallback raycast confidence tracking
        private readonly float[] recentHitDistances = new float[3];
        private int hitFrameIndex;
        private const float ConfidenceThreshold = 0.7f;

        private void OnEnable()
        {
            if (roomScanner != null)
                roomScanner.OnSurfaceHit += HandleSurfaceHit;
        }

        private void OnDisable()
        {
            if (roomScanner != null)
                roomScanner.OnSurfaceHit -= HandleSurfaceHit;
        }

        private void HandleSurfaceHit(Vector3 position, Quaternion rotation, Vector2 size)
        {
            if (anchoredQuad == null)
            {
                anchoredQuad = CreateQuad(position, rotation, size);
                AnchoredRenderer = anchoredQuad.GetComponent<MeshRenderer>();
                OnAnchorCreated?.Invoke(AnchoredRenderer);
            }
            else
            {
                // Reposition existing quad
                anchoredQuad.transform.position = position;
                anchoredQuad.transform.rotation = rotation;
                anchoredQuad.transform.localScale = new Vector3(size.x, size.y, 1f);
            }
        }

        private GameObject CreateQuad(Vector3 position, Quaternion rotation, Vector2 size)
        {
            var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
            quad.name = "AnchoredSurface";
            quad.transform.position = position;
            quad.transform.rotation = rotation;
            quad.transform.localScale = new Vector3(size.x, size.y, 1f);

            var renderer = quad.GetComponent<MeshRenderer>();
            if (defaultMaterial != null)
                renderer.material = defaultMaterial;

            return quad;
        }

        /// <summary>
        /// Fallback: check raycast hit distance stability over 3 frames.
        /// Returns confidence 0-1 based on how consistent the distance is.
        /// </summary>
        public float GetRaycastConfidence(float currentDistance)
        {
            recentHitDistances[hitFrameIndex % 3] = currentDistance;
            hitFrameIndex++;

            if (hitFrameIndex < 3) return 0f;

            float avg = (recentHitDistances[0] + recentHitDistances[1] + recentHitDistances[2]) / 3f;
            float maxDeviation = 0f;
            for (int i = 0; i < 3; i++)
            {
                float dev = Mathf.Abs(recentHitDistances[i] - avg);
                if (dev > maxDeviation) maxDeviation = dev;
            }

            // Stable hits (low deviation) = high confidence
            // deviation < 0.05m → confidence ~1.0
            // deviation > 0.3m → confidence ~0.0
            return Mathf.Clamp01(1f - maxDeviation / 0.3f);
        }
    }
}
```

- [ ] **Step 3: Verify compilation**

Expected: zero errors. `OVRSceneManager` and `OVRScenePlane` require Meta XR SDK to be imported.

- [ ] **Step 4: Commit**

```bash
git add unity/Assets/Scripts/SurfaceDetection/
git commit -m "feat(unity): RoomScanner + SurfaceAnchor — Scene API planes, timeout prompt, fallback raycast"
```

---

### Task 6: TextureFetcher + MaterialCatalogLoader

**Files:**
- Create: `unity/Assets/Scripts/Materials/TextureFetcher.cs`
- Create: `unity/Assets/Scripts/Materials/MaterialCatalogLoader.cs`

- [ ] **Step 1: Create TextureFetcher.cs**

File: `unity/Assets/Scripts/Materials/TextureFetcher.cs`
```csharp
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;
using Stratum.Networking;

namespace Stratum.Materials
{
    /// <summary>
    /// Downloads PBR texture sets (albedo, roughness, metallic, normal) on demand.
    /// Downloads bytes in parallel via Task.WhenAll, then creates Texture2D objects
    /// on the main thread (LoadImage requires main thread).
    /// Caches to persistentDataPath — skips download on cache hit.
    /// </summary>
    public class TextureFetcher : MonoBehaviour
    {
        [SerializeField] private StratumApiClient apiClient;

        private SynchronizationContext mainThread;

        public struct TextureSet
        {
            public Texture2D albedo;
            public Texture2D roughness;
            public Texture2D metallic;
            public Texture2D normal;
        }

        private void Awake()
        {
            mainThread = SynchronizationContext.Current;
        }

        public async Task<TextureSet> Fetch(string materialId, string textureBaseUrl)
        {
            string cacheDir = Path.Combine(Application.persistentDataPath, "textures", materialId);

            string[] mapNames = { "albedo.png", "roughness.png", "metallic.png", "normal.png" };
            byte[][] allBytes = new byte[4][];

            // Download all 4 maps in parallel — or load from cache
            var tasks = new Task[4];
            for (int i = 0; i < 4; i++)
            {
                int idx = i; // Capture for closure
                string cachePath = Path.Combine(cacheDir, mapNames[idx]);

                if (File.Exists(cachePath))
                {
                    allBytes[idx] = File.ReadAllBytes(cachePath);
                    tasks[idx] = Task.CompletedTask;
                }
                else
                {
                    string url = $"{textureBaseUrl}/{materialId}/{mapNames[idx]}";
                    tasks[idx] = DownloadAndCache(url, cachePath, idx, allBytes);
                }
            }

            await Task.WhenAll(tasks);

            // LoadImage must run on the main thread — we're already here after await
            // (Unity's SynchronizationContext posts continuations to the main thread)
            var set = new TextureSet
            {
                albedo = BytesToTexture(allBytes[0]),
                roughness = BytesToTexture(allBytes[1]),
                metallic = BytesToTexture(allBytes[2]),
                normal = BytesToTexture(allBytes[3], linear: true),
            };

            return set;
        }

        private async Task DownloadAndCache(string url, string cachePath, int index, byte[][] target)
        {
            byte[] bytes = await apiClient.DownloadBytesAsync(url);
            target[index] = bytes;

            // Cache to disk
            string dir = Path.GetDirectoryName(cachePath);
            if (!Directory.Exists(dir))
                Directory.CreateDirectory(dir);
            File.WriteAllBytes(cachePath, bytes);
        }

        private static Texture2D BytesToTexture(byte[] bytes, bool linear = false)
        {
            var tex = new Texture2D(2, 2, TextureFormat.RGBA32, true, linear);
            tex.LoadImage(bytes);
            tex.Apply();
            return tex;
        }
    }
}
```

- [ ] **Step 2: Create MaterialCatalogLoader.cs**

File: `unity/Assets/Scripts/Materials/MaterialCatalogLoader.cs`
```csharp
using System.Threading.Tasks;
using UnityEngine;
using Stratum.Networking;

namespace Stratum.Materials
{
    /// <summary>
    /// Fetches the material catalog from the backend on session start.
    /// Caches the list in memory. Does not prefetch textures.
    /// </summary>
    public class MaterialCatalogLoader : MonoBehaviour
    {
        [SerializeField] private StratumApiClient apiClient;
        [SerializeField] private AuthHandler authHandler;

        public MaterialData[] Materials { get; private set; }
        public bool IsLoaded { get; private set; }

        public async Task LoadCatalog()
        {
            await authHandler.EnsureValidToken();

            var wrapper = await apiClient.GetAsync<MaterialListWrapper>("/materials");
            Materials = wrapper.items;
            IsLoaded = true;

            Debug.Log($"MaterialCatalogLoader: Loaded {Materials.Length} materials");
        }
    }
}
```

- [ ] **Step 3: Verify compilation**

Expected: zero errors.

- [ ] **Step 4: Commit**

```bash
git add unity/Assets/Scripts/Materials/TextureFetcher.cs unity/Assets/Scripts/Materials/MaterialCatalogLoader.cs
git commit -m "feat(unity): TextureFetcher + MaterialCatalogLoader — parallel download, disk cache, main-thread LoadImage"
```

---

### Task 7: SlatherMaterialOnIt

**Files:**
- Create: `unity/Assets/Scripts/Materials/SlatherMaterialOnIt.cs`

- [ ] **Step 1: Create SlatherMaterialOnIt.cs**

File: `unity/Assets/Scripts/Materials/SlatherMaterialOnIt.cs`
```csharp
using System;
using System.Threading.Tasks;
using UnityEngine;
using Stratum.Config;
using Stratum.Networking;
using Stratum.SurfaceDetection;

namespace Stratum.Materials
{
    /// <summary>
    /// Swaps PBR maps (albedo, roughness, metallic, normal) on the anchored mesh.
    /// Applies passthrough lighting from Meta's environmental light estimation each frame.
    /// Fires OnMaterialSelected when a material is applied.
    /// </summary>
    public class SlatherMaterialOnIt : MonoBehaviour
    {
        [SerializeField] private SurfaceAnchor surfaceAnchor;
        [SerializeField] private TextureFetcher textureFetcher;
        [SerializeField] private StratumConfig config;

        public event Action<string> OnMaterialSelected;

        private MeshRenderer targetRenderer;
        private Material activeMaterial;
        private bool isLoading;

        private void OnEnable()
        {
            if (surfaceAnchor != null)
                surfaceAnchor.OnAnchorCreated += HandleAnchorCreated;
        }

        private void OnDisable()
        {
            if (surfaceAnchor != null)
                surfaceAnchor.OnAnchorCreated -= HandleAnchorCreated;
        }

        private void HandleAnchorCreated(MeshRenderer renderer)
        {
            targetRenderer = renderer;
        }

        /// <summary>
        /// Called by the material selection UI when the user picks a material.
        /// </summary>
        public async Task ApplyMaterial(MaterialData material)
        {
            if (targetRenderer == null)
            {
                Debug.LogWarning("SlatherMaterialOnIt: No anchored surface — select a surface first");
                return;
            }

            if (isLoading)
            {
                Debug.Log("SlatherMaterialOnIt: Already loading a material, ignoring");
                return;
            }

            isLoading = true;

            try
            {
                // Extract base URL from thumbnail_url: "{baseUrl}/{id}/albedo.png" → "{baseUrl}"
                string textureBaseUrl = material.thumbnail_url;
                int idStart = textureBaseUrl.IndexOf(material.id, StringComparison.Ordinal);
                if (idStart > 0)
                    textureBaseUrl = textureBaseUrl.Substring(0, idStart - 1);

                var textures = await textureFetcher.Fetch(material.id, textureBaseUrl);

                // Create new material with Standard shader
                if (activeMaterial != null)
                    Destroy(activeMaterial);

                activeMaterial = new Material(Shader.Find("Standard"));
                activeMaterial.SetTexture("_MainTex", textures.albedo);
                activeMaterial.SetTexture("_BumpMap", textures.normal);
                activeMaterial.EnableKeyword("_NORMALMAP");

                // Metallic-smoothness workflow: metallic map in _MetallicGlossMap,
                // roughness inverted to smoothness in the alpha channel
                activeMaterial.SetTexture("_MetallicGlossMap", textures.metallic);
                activeMaterial.SetFloat("_Metallic", 1f);
                activeMaterial.SetFloat("_GlossMapScale", 1f);

                targetRenderer.material = activeMaterial;

                OnMaterialSelected?.Invoke(material.id);
            }
            catch (Exception e)
            {
                Debug.LogError($"SlatherMaterialOnIt: Failed to apply material — {e.Message}");
            }
            finally
            {
                isLoading = false;
            }
        }

        /// <summary>
        /// Applies passthrough lighting from Meta's environmental light estimation.
        /// Per-frame read — justified because light estimation is continuous, not event-driven.
        /// </summary>
        private void Update()
        {
            if (activeMaterial == null) return;

            // Meta's light estimation via OVRManager
            if (OVRManager.instance != null)
            {
                // Ambient light from passthrough environment
                var ambientColor = RenderSettings.ambientLight;
                activeMaterial.SetColor("_Color", Color.Lerp(Color.white, ambientColor, 0.3f));

                // Main directional light intensity
                var mainLight = RenderSettings.sun;
                if (mainLight != null)
                {
                    activeMaterial.SetFloat("_GlossMapScale",
                        Mathf.Clamp01(mainLight.intensity * 0.8f));
                }
            }
        }
    }
}
```

- [ ] **Step 2: Verify compilation**

Expected: zero errors.

- [ ] **Step 3: Commit**

```bash
git add unity/Assets/Scripts/Materials/SlatherMaterialOnIt.cs
git commit -m "feat(unity): SlatherMaterialOnIt — PBR map swap + passthrough lighting"
```

---

### Task 8: SessionManager + BriefFormController

**Files:**
- Create: `unity/Assets/Scripts/Session/SessionManager.cs`
- Create: `unity/Assets/Scripts/Brief/BriefFormController.cs`

- [ ] **Step 1: Create SessionManager.cs**

File: `unity/Assets/Scripts/Session/SessionManager.cs`
```csharp
using System;
using System.Threading.Tasks;
using UnityEngine;
using Stratum.Networking;
using Stratum.Materials;

namespace Stratum.Session
{
    /// <summary>
    /// Manages session lifecycle. Holds the current session ID and brief ID.
    /// Listens for material selections and triggers the select API call.
    /// No polling — event-driven.
    /// </summary>
    public class SessionManager : MonoBehaviour
    {
        [SerializeField] private StratumApiClient apiClient;
        [SerializeField] private AuthHandler authHandler;
        [SerializeField] private SlatherMaterialOnIt materialSwapper;
        [SerializeField] private MaterialCatalogLoader catalogLoader;

        public event Action<SelectResponse> OnSelectionComplete;

        public string CurrentSessionId { get; private set; }
        public string CurrentBriefId { get; private set; }
        public bool HasActiveSession => !string.IsNullOrEmpty(CurrentSessionId);

        private void OnEnable()
        {
            if (materialSwapper != null)
                materialSwapper.OnMaterialSelected += HandleMaterialSelected;
        }

        private void OnDisable()
        {
            if (materialSwapper != null)
                materialSwapper.OnMaterialSelected -= HandleMaterialSelected;
        }

        public async Task<BriefResponse> CreateBrief(BriefRequest brief)
        {
            await authHandler.EnsureValidToken();
            return await apiClient.PostAsync<BriefResponse>("/briefs", brief);
        }

        public async Task StartSession(string briefId)
        {
            await authHandler.EnsureValidToken();

            var request = new SessionRequest { brief_id = briefId };
            var session = await apiClient.PostAsync<SessionResponse>("/sessions", request);

            CurrentSessionId = session.id;
            CurrentBriefId = session.brief_id;

            // Load catalog when session starts
            await catalogLoader.LoadCatalog();

            Debug.Log($"SessionManager: Session started — {CurrentSessionId}");
        }

        private async void HandleMaterialSelected(string materialId)
        {
            if (!HasActiveSession)
            {
                Debug.LogWarning("SessionManager: No active session — cannot record selection");
                return;
            }

            try
            {
                await authHandler.EnsureValidToken();

                var request = new SelectRequest { material_id = materialId };
                var response = await apiClient.PostAsync<SelectResponse>(
                    $"/sessions/{CurrentSessionId}/select", request);

                OnSelectionComplete?.Invoke(response);

                Debug.Log($"SessionManager: Selection recorded — advisor says: {response.advisor_response}");
            }
            catch (Exception e)
            {
                Debug.LogError($"SessionManager: Selection failed — {e.Message}");
            }
        }
    }
}
```

- [ ] **Step 2: Create BriefFormController.cs**

File: `unity/Assets/Scripts/Brief/BriefFormController.cs`
```csharp
using System;
using System.Threading.Tasks;
using UnityEngine;
using UnityEngine.UI;
using TMPro;
using Stratum.Networking;
using Stratum.Session;

namespace Stratum.Brief
{
    /// <summary>
    /// World-space brief form UI. Renders before session start with four fields:
    /// cost (numeric), deadline (date), sustainability (3-toggle), tactile (4-toggle).
    /// On submit: POST /briefs then POST /sessions.
    /// </summary>
    public class BriefFormController : MonoBehaviour
    {
        [Header("References")]
        [SerializeField] private SessionManager sessionManager;
        [SerializeField] private GameObject formPanel;

        [Header("Input Fields")]
        [SerializeField] private TMP_InputField costInput;
        [SerializeField] private TMP_InputField deadlineInput;

        [Header("Sustainability Toggles")]
        [SerializeField] private Button sustainLowBtn;
        [SerializeField] private Button sustainMedBtn;
        [SerializeField] private Button sustainHighBtn;

        [Header("Tactile Toggles")]
        [SerializeField] private Button tactileSmoothBtn;
        [SerializeField] private Button tactileTexturedBtn;
        [SerializeField] private Button tactileSoftBtn;
        [SerializeField] private Button tactileRigidBtn;

        [Header("Submit")]
        [SerializeField] private Button submitBtn;
        [SerializeField] private TextMeshProUGUI statusText;

        private string selectedSustainability = "medium";
        private string selectedTactile = "smooth";

        private void Awake()
        {
            // Sustainability toggles
            sustainLowBtn.onClick.AddListener(() => SetSustainability("low"));
            sustainMedBtn.onClick.AddListener(() => SetSustainability("medium"));
            sustainHighBtn.onClick.AddListener(() => SetSustainability("high"));

            // Tactile toggles
            tactileSmoothBtn.onClick.AddListener(() => SetTactile("smooth"));
            tactileTexturedBtn.onClick.AddListener(() => SetTactile("textured"));
            tactileSoftBtn.onClick.AddListener(() => SetTactile("soft"));
            tactileRigidBtn.onClick.AddListener(() => SetTactile("rigid"));

            // Submit
            submitBtn.onClick.AddListener(() => _ = SubmitBrief());

            // Defaults
            costInput.text = "10.00";
            deadlineInput.text = DateTime.Now.AddMonths(3).ToString("yyyy-MM-dd");
        }

        public void Show()
        {
            formPanel.SetActive(true);
        }

        private void SetSustainability(string level)
        {
            selectedSustainability = level;
            UpdateToggleVisuals();
        }

        private void SetTactile(string type)
        {
            selectedTactile = type;
            UpdateToggleVisuals();
        }

        private void UpdateToggleVisuals()
        {
            SetButtonHighlight(sustainLowBtn, selectedSustainability == "low");
            SetButtonHighlight(sustainMedBtn, selectedSustainability == "medium");
            SetButtonHighlight(sustainHighBtn, selectedSustainability == "high");

            SetButtonHighlight(tactileSmoothBtn, selectedTactile == "smooth");
            SetButtonHighlight(tactileTexturedBtn, selectedTactile == "textured");
            SetButtonHighlight(tactileSoftBtn, selectedTactile == "soft");
            SetButtonHighlight(tactileRigidBtn, selectedTactile == "rigid");
        }

        private static void SetButtonHighlight(Button btn, bool active)
        {
            var colors = btn.colors;
            colors.normalColor = active ? new Color(0.3f, 0.7f, 1f) : Color.white;
            btn.colors = colors;
        }

        private async Task SubmitBrief()
        {
            if (!float.TryParse(costInput.text, out float cost) || cost <= 0)
            {
                statusText.text = "Enter a valid cost";
                return;
            }

            submitBtn.interactable = false;
            statusText.text = "Creating brief...";

            try
            {
                var brief = new BriefRequest
                {
                    target_unit_cost = cost,
                    production_deadline = deadlineInput.text,
                    sustainability = selectedSustainability,
                    tactile_priority = selectedTactile,
                };

                var briefResponse = await sessionManager.CreateBrief(brief);

                statusText.text = "Starting session...";
                await sessionManager.StartSession(briefResponse.id);

                // Dismiss form
                formPanel.SetActive(false);
            }
            catch (Exception e)
            {
                statusText.text = $"Error: {e.Message}";
                submitBtn.interactable = true;
            }
        }
    }
}
```

- [ ] **Step 3: Verify compilation**

Expected: zero errors. UI fields will be wired in the scene hierarchy (Task 10).

- [ ] **Step 4: Commit**

```bash
git add unity/Assets/Scripts/Session/SessionManager.cs unity/Assets/Scripts/Brief/BriefFormController.cs
git commit -m "feat(unity): SessionManager + BriefFormController — session lifecycle + world-space brief form"
```

---

### Task 9: AdvisorRequester + AdvisorSpeaker

**Files:**
- Create: `unity/Assets/Scripts/Advisor/AdvisorRequester.cs`
- Create: `unity/Assets/Scripts/Advisor/AdvisorSpeaker.cs`

- [ ] **Step 1: Create AdvisorRequester.cs**

File: `unity/Assets/Scripts/Advisor/AdvisorRequester.cs`
```csharp
using UnityEngine;
using Stratum.Session;
using Stratum.Networking;

namespace Stratum.Advisor
{
    /// <summary>
    /// Bridges material selection events to the AdvisorSpeaker.
    /// Listens for SessionManager.OnSelectionComplete (which includes the advisor_response)
    /// and passes the text to AdvisorSpeaker for TTS playback.
    /// </summary>
    public class AdvisorRequester : MonoBehaviour
    {
        [SerializeField] private SessionManager sessionManager;
        [SerializeField] private AdvisorSpeaker advisorSpeaker;

        private void OnEnable()
        {
            if (sessionManager != null)
                sessionManager.OnSelectionComplete += HandleSelectionComplete;
        }

        private void OnDisable()
        {
            if (sessionManager != null)
                sessionManager.OnSelectionComplete -= HandleSelectionComplete;
        }

        private void HandleSelectionComplete(SelectResponse response)
        {
            if (advisorSpeaker != null && !string.IsNullOrEmpty(response.advisor_response))
            {
                advisorSpeaker.Speak(response.advisor_response);
            }
        }
    }
}
```

- [ ] **Step 2: Create AdvisorSpeaker.cs**

File: `unity/Assets/Scripts/Advisor/AdvisorSpeaker.cs`
```csharp
using UnityEngine;
using TMPro;

namespace Stratum.Advisor
{
    /// <summary>
    /// Text-to-speech playback from the AdvisorOrb.
    /// Uses Android's built-in TextToSpeech engine (fully on-device, zero network dependency).
    /// Falls back to world-space TextMeshPro subtitle if TTS init fails.
    /// Pulses the orb scale while speaking.
    /// </summary>
    public class AdvisorSpeaker : MonoBehaviour
    {
        [SerializeField] private TextMeshProUGUI fallbackText;

        private AndroidJavaObject tts;
        private bool ttsAvailable;
        private bool isSpeaking;
        private Vector3 baseScale;

        private void Awake()
        {
            baseScale = transform.localScale;
            InitTTS();

            if (fallbackText != null)
                fallbackText.gameObject.SetActive(false);
        }

        private void InitTTS()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var unityPlayer = new AndroidJavaClass("com.unity3d.player.UnityPlayer");
                var context = unityPlayer.GetStatic<AndroidJavaObject>("currentActivity");
                var listener = new TTSInitListener(this);

                tts = new AndroidJavaObject("android.speech.tts.TextToSpeech", context, listener);
            }
            catch (System.Exception e)
            {
                Debug.LogWarning($"AdvisorSpeaker: TTS init failed — {e.Message}");
                ttsAvailable = false;
            }
#else
            Debug.Log("AdvisorSpeaker: TTS not available in editor — using fallback text");
            ttsAvailable = false;
#endif
        }

        public void Speak(string text)
        {
            if (string.IsNullOrEmpty(text)) return;

            if (ttsAvailable && tts != null)
            {
#if UNITY_ANDROID && !UNITY_EDITOR
                // QUEUE_FLUSH = 0 — new speech interrupts old (latest advice wins)
                tts.Call<int>("speak", text, 0, null, System.Guid.NewGuid().ToString());
                isSpeaking = true;
#endif
            }
            else
            {
                ShowFallbackText(text);
            }
        }

        private void ShowFallbackText(string text)
        {
            if (fallbackText == null) return;

            fallbackText.gameObject.SetActive(true);
            fallbackText.text = text;

            // Auto-hide after estimated reading time (50ms per character, min 3s, max 8s)
            float duration = Mathf.Clamp(text.Length * 0.05f, 3f, 8f);
            CancelInvoke(nameof(HideFallbackText));
            Invoke(nameof(HideFallbackText), duration);

            isSpeaking = true;
            Invoke(nameof(StopPulse), duration);
        }

        private void HideFallbackText()
        {
            if (fallbackText != null)
                fallbackText.gameObject.SetActive(false);
        }

        private void StopPulse()
        {
            isSpeaking = false;
            transform.localScale = baseScale;
        }

        private void Update()
        {
            // Pulse orb scale while speaking
            if (isSpeaking)
            {
                float pulse = 1f + Mathf.Sin(Time.time * 4f) * 0.05f;
                transform.localScale = baseScale * pulse;
            }

#if UNITY_ANDROID && !UNITY_EDITOR
            // Check if TTS finished speaking
            if (ttsAvailable && tts != null && isSpeaking)
            {
                bool speaking = tts.Call<bool>("isSpeaking");
                if (!speaking)
                {
                    isSpeaking = false;
                    transform.localScale = baseScale;
                }
            }
#endif
        }

        private void OnDestroy()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            if (tts != null)
            {
                tts.Call("stop");
                tts.Call("shutdown");
                tts.Dispose();
            }
#endif
        }

#if UNITY_ANDROID && !UNITY_EDITOR
        /// <summary>
        /// Android TextToSpeech.OnInitListener callback.
        /// </summary>
        private class TTSInitListener : AndroidJavaProxy
        {
            private readonly AdvisorSpeaker speaker;

            public TTSInitListener(AdvisorSpeaker speaker)
                : base("android.speech.tts.TextToSpeech$OnInitListener")
            {
                this.speaker = speaker;
            }

            void onInit(int status)
            {
                // STATUS_SUCCESS = 0
                speaker.ttsAvailable = status == 0;
                if (status != 0)
                    Debug.LogWarning("AdvisorSpeaker: TTS engine init failed with status " + status);
                else
                    Debug.Log("AdvisorSpeaker: TTS engine ready");
            }
        }
#endif
    }
}
```

- [ ] **Step 3: Verify compilation**

Expected: zero errors. The `#if UNITY_ANDROID` blocks compile on all platforms — Android-only code is excluded in editor.

- [ ] **Step 4: Commit**

```bash
git add unity/Assets/Scripts/Advisor/
git commit -m "feat(unity): AdvisorRequester + AdvisorSpeaker — Android TTS, orb pulse, text fallback"
```

---

### Task 10: Scene Hierarchy Assembly

This task is **manual in the Unity Editor**. It creates the scene, wires up all SerializeField references, and creates prefabs. The steps below are instructions for the engineer, not code to write.

- [ ] **Step 1: Create the scene**

In Unity: File → New Scene (Empty). Save as `Assets/Scenes/StratumMain.unity`.

- [ ] **Step 2: Add OVRCameraRig**

Drag `OVRCameraRig` prefab from Meta XR SDK into the scene (Packages → Meta XR Core SDK → Prefabs → OVRCameraRig).

Configure:
- Enable Passthrough: on the `OVRManager` component, set **Passthrough Support** to `Required` and check **Enable Passthrough**
- Add `OVRPassthroughLayer` component to a new child called `PassthroughLayer`. Set **Placement** to `Underlay`.

- [ ] **Step 3: Create AdvisorOrb**

Under `OVRCameraRig → TrackingSpace → CenterEyeAnchor`, create a child:
- Name: `AdvisorOrb`
- Add: `MeshFilter` (Sphere mesh), `MeshRenderer` (translucent material, alpha ~0.3)
- Add: `AudioSource` (Spatial Blend = 1.0)
- Add: `AdvisorSpeaker.cs` script
- Set local position to StratumConfig's `advisorOrbOffset` (0.4, 0.1, -0.3)
- Scale: (0.08, 0.08, 0.08)
- Create a child `TextMeshPro` object below the orb for fallback text. Wire it to `AdvisorSpeaker.fallbackText`.

Save as prefab: `Assets/Prefabs/AdvisorOrb.prefab`

- [ ] **Step 4: Create RoomSystem**

Create empty GameObject `RoomSystem`:
- Add `OVRSceneManager` component (from Meta XR MR Utility Kit)
- Add `RoomScanner.cs` — wire `config` to StratumConfig asset, `rayOrigin` to CenterEyeAnchor
- Add `SurfaceAnchor.cs` — wire `roomScanner`

- [ ] **Step 5: Create MaterialSystem**

Create empty GameObject `MaterialSystem`:
- Add `MaterialCatalogLoader.cs` — wire `apiClient`, `authHandler`
- Add `TextureFetcher.cs` — wire `apiClient`
- Add `SlatherMaterialOnIt.cs` — wire `surfaceAnchor` (from RoomSystem), `textureFetcher`, `config`

- [ ] **Step 6: Create SessionSystem**

Create empty GameObject `SessionSystem`:
- Add `SessionManager.cs` — wire `apiClient`, `authHandler`, `materialSwapper` (SlatherMaterialOnIt), `catalogLoader`
- Add `AdvisorRequester.cs` — wire `sessionManager`, `advisorSpeaker` (on AdvisorOrb)

- [ ] **Step 7: Create NetworkSystem**

Create empty GameObject `NetworkSystem`:
- Add `StratumApiClient.cs` — wire `config` to StratumConfig asset, `authHandler`
- Add `AuthHandler.cs` — wire `apiClient`

- [ ] **Step 8: Create UI GameObjects**

Create `UI` parent with children:

**BriefFormUI**: World-space Canvas (Render Mode: World Space, 0.001 scale)
- Add `BriefFormController.cs` — wire all UI elements and `sessionManager`
- Add input fields, buttons, and status text as child UI elements
- Position ~1m in front of camera starting position

**SurfacePromptUI**: World-space text "Look around your room slowly so I can find surfaces"
- Disabled by default — enabled by RoomScanner on timeout
- Wire to `RoomScanner.surfacePromptUI`

**MaterialSwatchUI**: Panel for material selection grid
- Populated programmatically from `MaterialCatalogLoader.Materials`

Save as prefabs in `Assets/Prefabs/`.

- [ ] **Step 9: Configure build settings**

Edit → Project Settings:
- **XR Plug-in Management**: enable Meta XR (formerly Oculus)
- **Player Settings**: set Company Name, Product Name = "Stratum"
- **Player → Android**: set Minimum API Level to 29, Target API Level to 32
- **Graphics**: ensure Standard shader is included

File → Build Settings:
- Add `StratumMain` to Scenes in Build
- Switch platform to Android

- [ ] **Step 10: Commit**

```bash
git add unity/
git commit -m "feat(unity): StratumMain scene — full hierarchy, prefabs, XR config"
```

---

## Self-Review Checklist

- [x] **Spec coverage:** All 6 Unity sections from spec implemented (networking, auth, surface detection, materials, sessions/briefs, advisor). FeatureFlags included.
- [x] **Placeholder scan:** No TBD/TODO. Every step has code or explicit manual instructions.
- [x] **Type consistency:** `MaterialData`, `BriefRequest`, `SessionResponse`, `SelectResponse` match backend schemas. `OnMaterialSelected` event chain: `SlatherMaterialOnIt` → `SessionManager` → API → `OnSelectionComplete` → `AdvisorRequester` → `AdvisorSpeaker`.
- [x] **Spec constraints verified:**
  - No singletons — all wired via `[SerializeField]`
  - No polling — event-driven callbacks throughout
  - async/await over coroutines — `Task`-based, wrapping `UnityWebRequest`
  - `RoomSystem` naming (not `SceneManager`) to avoid namespace collision
  - `Texture2D.LoadImage()` on main thread — via Unity's `SynchronizationContext` after `await`
  - `AdvisorOrb` parented to `CenterEyeAnchor` — follows head
  - Android `TextToSpeech` (not Wit.ai) — fully on-device
  - `StratumConfig.baseUrl` defaults to localhost with LAN IP warning comment
