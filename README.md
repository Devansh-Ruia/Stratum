# Stratum

Mixed reality material design tool for Meta Quest 3. Point at a physical object, re-skin it with PBR materials lit by the actual room, and get AI advisory when a choice conflicts with your project brief.

## Quick Start

### Prerequisites

- Docker + Docker Compose
- An [Anthropic API key](https://console.anthropic.com/)

### Setup

```bash
# 1. Configure environment
cp backend/.env.example backend/.env
# Edit backend/.env — fill in ANTHROPIC_API_KEY and TOKEN_SECRET
# If using Quest headset, replace localhost with your machine's LAN IP

# 2. Start services
cd infra && docker-compose up -d

# 3. Run migrations
docker-compose exec backend alembic upgrade head

# 4. Seed material catalog
docker-compose exec backend python seed.py

# 5. Verify
curl http://localhost:8000/health
```

The backend is now running at `http://localhost:8000`.

### Running Tests

```bash
# Postgres must be running (docker-compose up -d postgres)
cd backend
pip install -r requirements.txt
python -m pytest tests/ -v
```

### API Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | /auth/register | No | Create account |
| POST | /auth/login | No | Get access token |
| POST | /auth/refresh | Cookie | Rotate refresh token |
| GET | /materials | Yes | List material catalog |
| GET | /materials/{id} | Yes | Get single material |
| GET | /textures/{id}/{map} | No | PBR texture files |
| POST | /briefs | Yes | Create project brief |
| GET | /briefs | Yes | List your briefs |
| GET | /briefs/{id} | Yes | Get single brief |
| POST | /sessions | Yes | Start design session |
| GET | /sessions | Yes | List your sessions |
| GET | /sessions/{id} | Yes | Get single session |
| POST | /sessions/{id}/select | Yes | Select material + AI advice |

### Rate Limits

- Auth endpoints: 10 req/min per IP
- Material catalog: 60 req/min per user
- AI advisor: 20 req/min per user

### Quest Setup

On Quest, `localhost` points to the headset. Set `TEXTURE_BASE_URL` in `backend/.env` and `baseUrl` in Unity's `StratumConfig` to your host machine's LAN IP (e.g., `http://192.168.1.100:8000`).
