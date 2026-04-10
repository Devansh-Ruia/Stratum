# Stratum — Design Specification

Mixed reality material design tool for Meta Quest 3. A designer puts on the headset, points at a physical object, and re-skins it in real time with PBR-accurate materials lit by the actual room. An AI advisor watches their active brief and speaks up when a material choice conflicts with constraints.

## Stack

- **Backend**: FastAPI (Python 3.11), SQLAlchemy async, Alembic migrations
- **Database**: PostgreSQL 16
- **Cache/Rate Limiting**: Redis 7
- **AI**: Anthropic Claude API (claude-sonnet-4-6)
- **Client**: Unity 2022.3 LTS + Meta XR SDK (Presence Platform)
- **Auth**: Username + password, bcrypt hashing, short-lived JWT access tokens + rotated refresh tokens

## Architecture: Modular Monolith

Single FastAPI app with strict domain modules. Each module owns its routes, models, and schemas. Shared infra (DB session, Redis client, auth dependencies) lives in `core/`. No cross-imports between domain modules except through `core/`.

Chosen over layered monolith (adding a feature touches every layer) and event-driven (over-engineered for MVP — spec requires synchronous request/response for advisor).

---

## File Structure

```
stratum/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                    # FastAPI app factory, middleware, lifespan
│   │   ├── config.py                  # Pydantic Settings — all env vars
│   │   ├── database.py                # Async SQLAlchemy engine + session factory
│   │   ├── redis.py                   # Redis client init
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── security.py            # Password hashing, token creation/verification
│   │   │   ├── dependencies.py        # get_current_user, get_db, get_redis
│   │   │   └── rate_limit.py          # Redis-backed rate limiter dependency
│   │   ├── auth/
│   │   │   ├── __init__.py
│   │   │   ├── router.py              # POST /register, POST /login, POST /refresh
│   │   │   ├── models.py              # User SQLAlchemy model
│   │   │   └── schemas.py             # Pydantic request/response DTOs
│   │   ├── catalog/
│   │   │   ├── __init__.py
│   │   │   ├── router.py              # GET /materials, GET /materials/{id}
│   │   │   ├── models.py              # Material SQLAlchemy model
│   │   │   └── schemas.py             # MaterialOut (projected fields only)
│   │   ├── sessions/
│   │   │   ├── __init__.py
│   │   │   ├── router.py              # CRUD for briefs + sessions + selections
│   │   │   ├── models.py              # Brief, Session, MaterialSelection models
│   │   │   └── schemas.py
│   │   └── advisor/
│   │       ├── __init__.py
│   │       ├── brief_cop.py           # Builds Claude prompt, parses response
│   │       └── schemas.py             # AdvisorResponse model
│   ├── tests/
│   │   ├── test_auth.py
│   │   ├── test_catalog.py
│   │   ├── test_sessions.py
│   │   └── test_advisor.py
│   ├── migrations/
│   │   ├── env.py
│   │   └── versions/
│   ├── seed.py                        # Seeds material catalog from seed_materials.json
│   ├── seed_materials.json
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .dockerignore
│   └── .env.example
├── assets/
│   └── textures/                      # PBR texture files, mounted as volume
│       └── {material_id}/
│           ├── albedo.png
│           ├── roughness.png
│           ├── metallic.png
│           └── normal.png
├── unity/
│   ├── Assets/
│   │   ├── Scripts/
│   │   │   ├── Networking/
│   │   │   │   ├── StratumApiClient.cs
│   │   │   │   ├── AuthHandler.cs
│   │   │   │   └── ApiTypes.cs
│   │   │   ├── SurfaceDetection/
│   │   │   │   ├── RoomScanner.cs
│   │   │   │   └── SurfaceAnchor.cs
│   │   │   ├── Materials/
│   │   │   │   ├── MaterialCatalogLoader.cs
│   │   │   │   ├── SlatherMaterialOnIt.cs
│   │   │   │   └── TextureFetcher.cs
│   │   │   ├── Advisor/
│   │   │   │   ├── AdvisorRequester.cs
│   │   │   │   └── AdvisorSpeaker.cs
│   │   │   ├── Brief/
│   │   │   │   └── BriefFormController.cs
│   │   │   ├── Session/
│   │   │   │   └── SessionManager.cs
│   │   │   └── FeatureFlags.cs         # Named constants for deferred features
│   │   ├── Prefabs/
│   │   │   ├── AdvisorOrb.prefab
│   │   │   ├── SurfacePromptUI.prefab
│   │   │   ├── MaterialSwatchUI.prefab
│   │   │   └── BriefFormUI.prefab
│   │   ├── Scenes/
│   │   │   └── StratumMain.unity
│   │   └── Config/
│   │       └── StratumConfig.asset
│   └── Packages/
│       └── manifest.json
├── infra/
│   ├── docker-compose.yml
│   └── init.sql
└── README.md
```

---

## Database Schema

### users

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, generated |
| username | TEXT | UNIQUE, NOT NULL |
| password_hash | TEXT | NOT NULL |
| created_at | TIMESTAMPTZ | DEFAULT now() |

### briefs

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, generated |
| user_id | UUID | FK -> users, NOT NULL |
| target_unit_cost | NUMERIC(10,2) | NOT NULL |
| production_deadline | DATE | NOT NULL |
| sustainability | TEXT | CHECK (low, medium, high) |
| tactile_priority | TEXT | CHECK (smooth, textured, soft, rigid) |
| created_at | TIMESTAMPTZ | DEFAULT now() |

Briefs are immutable once created. No PUT/DELETE for MVP.

**Sustainability mapping** (used by BriefCop to compare brief enum against material score):
- `low` = score 1-3 acceptable
- `medium` = score 4-6 acceptable
- `high` = score 7-10 required

If the brief says `high` and the material scores 4, that's a conflict. BriefCop includes this mapping in the prompt context.

### sessions

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, generated |
| user_id | UUID | FK -> users, NOT NULL |
| brief_id | UUID | FK -> briefs, NOT NULL |
| created_at | TIMESTAMPTZ | DEFAULT now() |

`user_id` is denormalized alongside `brief_id` — every ownership query filters by `user_id`, avoiding a join through briefs just to check access.

### material_selections

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, generated |
| session_id | UUID | FK -> sessions, NOT NULL |
| material_id | UUID | FK -> materials, NOT NULL |
| selected_at | TIMESTAMPTZ | DEFAULT now() |

**OWNERSHIP NOTE**: This table has no `user_id` column. Every query must join through `sessions` to enforce ownership: `JOIN sessions ON material_selections.session_id = sessions.id WHERE sessions.user_id = :current_user_id`. This is the one place where ownership is not a single WHERE clause. The repository layer must include an explicit comment about this join requirement.

### materials

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, generated |
| name | TEXT | NOT NULL |
| tags | TEXT[] | |
| cost_per_unit | NUMERIC(10,2) | |
| sustainability_score | INT | CHECK 1-10 |
| tactile_type | TEXT | CHECK (smooth, textured, soft, rigid) |
| description | TEXT | Backend-only, not projected to client |
| composition | TEXT | Backend-only, not projected to client |
| created_at | TIMESTAMPTZ | DEFAULT now() |

No `thumbnail_url` column. The URL is computed at response time in the Pydantic schema: `{TEXTURE_BASE_URL}/{material_id}/albedo.png`.

`description` and `composition` exist so BriefCop can give Claude richer context than numbers alone.

### refresh_tokens

| Column | Type | Constraints |
|---|---|---|
| id | UUID | PK, generated |
| user_id | UUID | FK -> users, NOT NULL |
| token_hash | TEXT | NOT NULL |
| expires_at | TIMESTAMPTZ | NOT NULL |
| revoked | BOOL | DEFAULT false |
| created_at | TIMESTAMPTZ | DEFAULT now() |

All FKs cascade on delete from users.

---

## Auth System

### Registration
- `POST /auth/register` with `{username, password}`
- Validate: username unique, password minimum 8 chars
- Hash password with bcrypt (via passlib)
- Return `{id, username, created_at}` — no tokens on register

### Login
- `POST /auth/login` with `{username, password}`
- Verify password against stored hash
- Generate access token: JWT signed with HS256, payload `{sub: user_id, exp: now+15min}`, signed with `TOKEN_SECRET` env var
- Generate refresh token: 64-byte random hex, hashed with SHA-256 before storage in `refresh_tokens`
- Access token in response body
- Refresh token in `Set-Cookie: refresh_token=<raw>; HttpOnly; Secure; SameSite=Strict; Path=/auth/refresh; Max-Age=604800`
- Raw refresh token never in JSON response body

### Refresh
- `POST /auth/refresh` — no body, reads refresh token from cookie
- Hash incoming token, look up in `refresh_tokens` where `revoked = false AND expires_at > now()`
- If valid: revoke old token, issue new refresh + new access token (token rotation)
- Replayed revoked token is logged as potential compromise (no lockout for MVP)

### Access Control
```python
async def get_current_user(token = Depends(oauth2_scheme), db = Depends(get_db)) -> User:
    # Decode JWT, extract user_id, query user, return or 401
```
Every protected route depends on `get_current_user`. Ownership enforced at query level.

### Auth Rate Limits
- `/auth/register`, `/auth/login`, `/auth/refresh`: 10 req/min per IP
- Redis key: `ratelimit:stingy:auth:{ip}`, TTL 60s
- Returns 429 with `Retry-After` header

### Unity Client: AuthHandler.cs
The Quest headset is not a browser. Cookie handling is not automatic.
- On login response: manually parse `Set-Cookie` header, extract raw refresh token
- Store refresh token in Android Keystore via `AndroidJavaObject` bridge (fallback: encrypted `PlayerPrefs`)
- Before each request: check access token expiry locally (decoded from JWT, no network call)
- On expiry: call `POST /auth/refresh` with manually-attached `Cookie: refresh_token=<value>` header
- On refresh failure (401): fire `OnAuthFailed` event, return to login UI

---

## Material Catalog

### Endpoints

**`GET /materials`** — list all materials
- Auth required
- Rate limit: 60 req/min per user, Redis key `ratelimit:stingy:catalog:{user_id}`
- Returns array of `MaterialOut`:
  ```json
  {
    "id": "uuid",
    "name": "Chrome-Tanned Full Grain Leather",
    "thumbnail_url": "{TEXTURE_BASE_URL}/{id}/albedo.png",
    "tags": ["leather", "premium", "organic"],
    "cost_per_unit": 12.50,
    "sustainability_score": 6,
    "tactile_type": "smooth"
  }
  ```
- `thumbnail_url` computed in Pydantic schema from `material.id` + `TEXTURE_BASE_URL` setting
- No pagination for MVP (catalog is ~20-30 seeded materials)

**`GET /materials/{id}`** — single material
- Same projection, same rate limit bucket
- 404 if not found

**`GET /textures/{material_id}/{map_name}`** — serves PBR texture files
- FastAPI `StaticFiles` mount pointing to `assets/textures/` volume
- Serves: `albedo.png`, `roughness.png`, `metallic.png`, `normal.png`
- No auth — textures are stock content, not user IP. Catalog list endpoint is the auth gate.

### Field Projection

| Field | In DB | In MaterialOut | Sent to Claude |
|---|---|---|---|
| id | yes | yes | yes |
| name | yes | yes | yes |
| tags | yes | yes | yes |
| cost_per_unit | yes | yes | yes |
| sustainability_score | yes | yes | yes |
| tactile_type | yes | yes | yes |
| description | yes | no | yes |
| composition | yes | no | yes |
| thumbnail_url | no (computed) | yes | no |

### Seeding
`seed.py` reads `seed_materials.json` and inserts into DB. Uses `INSERT ... ON CONFLICT (id) DO UPDATE` — idempotent, re-runnable.

**Texture validation**: before inserting each material, `seed.py` checks that `assets/textures/{material_id}/` exists and contains all 4 required files (`albedo.png`, `roughness.png`, `metallic.png`, `normal.png`). If any are missing, logs a clear error naming the missing directory/files and skips that material. This prevents silent broken texture URLs that would only surface when a designer selects the material in the headset.

### Unity Side

**`MaterialCatalogLoader.cs`**: fetches `GET /materials` on session start, caches list in memory. Does not prefetch textures.

**`TextureFetcher.cs`**: downloads 4-map texture set on demand per material selection.
- Downloads bytes in parallel via `Task.WhenAll`
- **`Texture2D.LoadImage()` must run on the main thread** — capture Unity's `SynchronizationContext` on `Awake()`, post `LoadImage()` calls back to it after parallel downloads complete
- Caches to `Application.persistentDataPath/textures/{materialId}/` — checks disk first, skips download on hit
- No cache invalidation for MVP (catalog is immutable)

---

## Sessions & Briefs

### Brief Endpoints

**`POST /briefs`** — create a brief
- Auth required
- Body: `{target_unit_cost, production_deadline, sustainability, tactile_priority}`
- `user_id` from `get_current_user`, never from request body
- Returns `BriefOut: {id, target_unit_cost, production_deadline, sustainability, tactile_priority, created_at}`

**`GET /briefs`** — list user's briefs
- `WHERE user_id = :current_user_id`

**`GET /briefs/{id}`** — single brief
- `WHERE id = :id AND user_id = :current_user_id`
- 404 if not found or not owned (no distinction)

No PUT or DELETE. Briefs are immutable — create a new one for different constraints.

### Session Endpoints

**`POST /sessions`** — create a session
- Auth required
- Body: `{brief_id}`
- Validates brief exists and belongs to current user
- Sets `user_id` from token (defense in depth)
- Returns `SessionOut: {id, created_at, brief_id, material_selections: []}`

**`GET /sessions`** — list user's sessions
- `WHERE user_id = :current_user_id`
- `material_selections` is `[{material_id, selected_at}]` — IDs and timestamps only

**`GET /sessions/{id}`** — single session
- `WHERE id = :id AND user_id = :current_user_id`

**`POST /sessions/{id}/select`** — record a material selection + get advisor response
- Auth required
- Body: `{material_id}`
- Validates session ownership and material existence
- Inserts `material_selection` row (always succeeds)
- Calls advisor inline (best-effort, see Advisor section)
- Returns:
  ```json
  {
    "selection": {"material_id": "uuid", "selected_at": "..."},
    "advisor_response": "That chrome leather hits your cost target but scores 4 on sustainability..."
  }
  ```
- Always returns 200 — advisor failures produce fallback text, never 500s

### Unity Side

**`BriefFormController.cs`**: world-space UI panel before session start. Four fields: cost (numeric keypad), deadline (date picker), sustainability (3-button toggle), tactile (4-button toggle). On submit: POST /briefs then POST /sessions. Uses Meta Interaction SDK `PointableCanvas` for hand/controller input.

**`SessionManager.cs`**: holds current session ID and brief ID. Exposes `OnMaterialSelected(materialId)` event. On fire: calls `POST /sessions/{id}/select`, passes `advisor_response` to `AdvisorSpeaker`. No polling — event-driven.

---

## AI Advisor (BriefCop)

### Prompt Architecture

**System prompt** (static constant in `brief_cop.py`):
```
You are a material design advisor for industrial and product designers.
You evaluate material selections against a project brief.
You speak in 1-2 short sentences maximum. Be direct.
If the material conflicts with a brief constraint, flag the specific
conflict and suggest what to look at instead.
If it's a strong match, confirm briefly.
Do not hedge. Do not use filler. Do not ask follow-up questions.
```

**User message** (constructed per request):
```
Brief:
- Target unit cost: $15.00
- Production deadline: 2026-06-01
- Sustainability priority: high (requires score 7-10)
- Tactile priority: textured

Sustainability scale: low = 1-3, medium = 4-6, high = 7-10.

Selected material:
- Name: Chrome-Tanned Full Grain Leather
- Cost per unit: $12.50
- Sustainability score: 4/10
- Tactile type: smooth
- Description: Traditional chrome-tanned cowhide...
- Composition: Bovine leather, chrome tanning agents...
- Tags: leather, premium, traditional

Evaluate this material against the brief.
```

### Claude API Call
- Model: `claude-sonnet-4-6`
- `max_tokens: 150`
- `temperature: 0.3`
- No streaming — complete server-side, send full string
- Timeout: 5 seconds via `asyncio.wait_for`

### Handler Flow (inside POST /sessions/{id}/select)

1. Validate session ownership + material existence
2. Insert `material_selection` row — **this always succeeds**
3. Check advisor rate limit: `ratelimit:stingy:advisor:{user_id}`, 20 req/min
   - If exceeded: `advisor_response = "Advisor is cooling down — check your brief manually."`
   - Skip to step 6
4. Fetch brief (by `session.brief_id`) + full material (including description, composition)
5. Call `BriefCop.evaluate(brief, material)`
   - On timeout: log warning, fallback string
   - On API error: log error, fallback string `"Couldn't reach the advisor — check your brief manually."`
   - On success: `advisor_response = Claude's text`
6. Return `{selection, advisor_response}` — always 200

### Error Logging
- Timeout: `logger.warning("BriefCop timed out for session={} material={}")`
- API error: `logger.error("BriefCop API error: {}", exc_info=True)`
- Rate limit hit: `logger.info("BriefCop rate limited for user={}")` — normal, info level

### What BriefCop Does NOT Do
- No conversation history — each evaluation is stateless
- No function calling or tool use — plain text in/out
- No retry on failure — one shot, fallback, done
- No response caching — same inputs may get slightly different wording

### Unity Side: AdvisorSpeaker.cs

- Text-to-speech via **Android's built-in `TextToSpeech` engine** — fully on-device, zero network dependency
- Initialized on `Awake()` via `AndroidJavaObject`:
  ```csharp
  tts = new AndroidJavaObject("android.speech.tts.TextToSpeech", context, listener);
  ```
- `QUEUE_FLUSH` mode: new advice interrupts old — latest wins
- While speaking: `AdvisorOrb` pulses scale via `Mathf.Sin` animation
- On TTS init failure: falls back to world-space `TextMeshPro` subtitle below the orb

---

## Unity Client Architecture

### Scene Hierarchy (StratumMain.unity)

```
StratumMain
├── OVRCameraRig
│   └── CenterEyeAnchor
│       └── AdvisorOrb              # Parented — follows head
│           ├── AudioSource (spatial blend 1.0)
│           ├── MeshRenderer (translucent sphere)
│           └── AdvisorSpeaker.cs
├── PassthroughLayer                # OVRPassthroughLayer
├── RoomSystem [GameObject]         # Named RoomSystem, not SceneManager (avoids namespace collision)
│   ├── RoomScanner.cs
│   └── SurfaceAnchor.cs
├── MaterialSystem [GameObject]
│   ├── MaterialCatalogLoader.cs
│   ├── TextureFetcher.cs
│   └── SlatherMaterialOnIt.cs
├── SessionSystem [GameObject]
│   ├── SessionManager.cs
│   └── AdvisorRequester.cs
├── NetworkSystem [GameObject]
│   ├── StratumApiClient.cs
│   └── AuthHandler.cs
├── UI [GameObject]
│   ├── BriefFormUI
│   │   └── BriefFormController.cs
│   ├── MaterialSwatchUI
│   └── SurfacePromptUI
└── Config
    └── StratumConfig (ScriptableObject ref)
```

### Dependency Flow

All wired via `[SerializeField]` in inspector. No singletons, no `FindObjectOfType`, no static instances.

```
StratumConfig (ScriptableObject)
    ↓
StratumApiClient ←── AuthHandler
    ↓
MaterialCatalogLoader, SessionManager, AdvisorRequester
    ↓ events
SessionManager.OnMaterialSelected → AdvisorRequester → AdvisorSpeaker
RoomScanner.OnSurfaceDetected → SurfaceAnchor
SlatherMaterialOnIt ←── SurfaceAnchor (target mesh), TextureFetcher (texture data)
```

### Script Responsibilities

**StratumApiClient.cs**: single HTTP layer. Wraps `UnityWebRequest` with async/await (`Task`-based). Reads base URL from `StratumConfig`. Generic `GetAsync<T>` and `PostAsync<T>` methods. Token attached by `AuthHandler`.

**RoomScanner.cs**: Scene API integration via `OVRSceneManager`. 5-second timeout — if no planes detected, shows `SurfacePromptUI`. Exposes `OnSurfaceDetected(OVRScenePlane)` event.

**SurfaceAnchor.cs**: creates/reuses quad mesh aligned to detected plane. Fallback raycast with confidence threshold (hit distance stability over 3 frames, threshold > 0.7). No silent placement on nothing.

**SlatherMaterialOnIt.cs**: swaps PBR maps on anchored mesh. Creates new Material instance, assigns albedo/roughness/metallic/normal. Applies passthrough lighting via Meta's environmental light estimation API per frame in `Update()` (justified — light estimation is a per-frame read, not an event). Fires `OnMaterialSelected`.

**AdvisorRequester.cs**: listens for `OnMaterialSelected`, calls `POST /sessions/{id}/select`, passes `advisor_response` to `AdvisorSpeaker`.

### FeatureFlags.cs

Named constants for deferred features — trackable, grep-able, no TODO comments.

```csharp
public static class FeatureFlags
{
    public const bool DEFERRED_GAUSSIAN_SPLAT_SUPPORT = false;
}
```

### StratumConfig (ScriptableObject)

```csharp
[CreateAssetMenu(fileName = "StratumConfig", menuName = "Stratum/Config")]
public class StratumConfig : ScriptableObject
{
    // NOTE: On Quest, localhost points to the headset itself.
    // Set this to the host machine's LAN IP for dev.
    public string baseUrl = "http://localhost:8000";
    public float requestTimeoutSeconds = 10f;
    public float roomScanTimeoutSeconds = 5f;
    public Vector3 advisorOrbOffset = new Vector3(0.4f, 0.1f, -0.3f);
}
```

---

## Infrastructure

### docker-compose.yml

Three services: postgres (16-alpine), redis (7-alpine), backend.

- Backend depends on both being healthy before starting
- `assets/textures` mounted as read-only volume at `/app/textures`
- `ANTHROPIC_API_KEY` and `TOKEN_SECRET` have no defaults — must be set explicitly
- `POSTGRES_PASSWORD` has dev default `stratum_dev`
- No nginx/reverse proxy for MVP

### TEXTURE_BASE_URL

Set in backend's `.env`. **Must use the host machine's LAN IP, not localhost**, because the Quest client fetches these URLs and `localhost` on Quest points to the headset. `.env.example` includes a warning comment.

### backend/Dockerfile

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### backend/.dockerignore

```
__pycache__
*.pyc
.env
tests/
.pytest_cache/
```

### Startup Sequence

```
1. cp backend/.env.example backend/.env     # fill in ANTHROPIC_API_KEY, TOKEN_SECRET, LAN IP
2. cd infra && docker-compose up -d          # starts postgres + redis + backend
3. docker-compose exec backend alembic upgrade head   # runs migrations
4. docker-compose exec backend python seed.py         # seeds material catalog
5. Open Unity project, set StratumConfig.baseUrl to host machine's LAN IP
6. Build & Run to Quest 3
```

---

## Rate Limits Summary

| Endpoint | Limit | Redis Key | Scope |
|---|---|---|---|
| `/auth/*` | 10 req/min | `ratelimit:stingy:auth:{ip}` | Per IP |
| `GET /materials` | 60 req/min | `ratelimit:stingy:catalog:{user_id}` | Per user |
| Advisor (in `/sessions/{id}/select`) | 20 req/min | `ratelimit:stingy:advisor:{user_id}` | Per user, Claude call only |

When advisor rate limit is hit, the selection still records. Advisor returns "Advisor is cooling down — check your brief manually."

---

## What Is NOT Built

- No multi-user colocation
- No material upload by users (catalog is seeded, read-only)
- No payment or billing
- No admin dashboard
- No mobile or WebXR fallback
- No email verification or password reset
- No OAuth/SSO
- No pagination (catalog is small)
- No texture cache invalidation (catalog is immutable)
- No conversation history in advisor (stateless per selection)

---

## Build Order

1. DB schema (Alembic migration with all 6 tables)
2. Auth (register, login, refresh, rate limiting)
3. Material catalog (models, seeding, endpoints, texture serving)
4. Sessions & briefs (CRUD, ownership enforcement, material selection)
5. Advisor (BriefCop, inline in select endpoint, timeout/fallback)
6. Unity integration (networking, scene setup, surface detection, material swap, advisor playback)
