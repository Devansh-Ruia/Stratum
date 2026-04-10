import uuid
from datetime import datetime, timezone, timedelta

from app.core.security import hash_password, verify_password, create_access_token, decode_access_token


class TestPasswordHashing:
    def test_hash_and_verify_correct_password(self):
        hashed = hash_password("mysecretpassword")
        assert verify_password("mysecretpassword", hashed) is True

    def test_reject_wrong_password(self):
        hashed = hash_password("mysecretpassword")
        assert verify_password("wrongpassword", hashed) is False

    def test_hashes_are_unique(self):
        h1 = hash_password("same")
        h2 = hash_password("same")
        assert h1 != h2  # bcrypt salts differ


class TestJWT:
    def test_create_and_decode_access_token(self):
        user_id = uuid.uuid4()
        token = create_access_token(user_id)
        payload = decode_access_token(token)
        assert payload["sub"] == str(user_id)
        assert "exp" in payload

    def test_expired_token_returns_none(self):
        user_id = uuid.uuid4()
        token = create_access_token(user_id, expires_delta=timedelta(seconds=-1))
        assert decode_access_token(token) is None

    def test_invalid_token_returns_none(self):
        assert decode_access_token("garbage.token.here") is None


# ── Import helpers ──
from tests.conftest import create_test_user


class TestRegister:
    async def test_register_success(self, client):
        response = await client.post("/auth/register", json={
            "username": "newuser",
            "password": "securepass123",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["username"] == "newuser"
        assert "id" in data
        assert "password_hash" not in data

    async def test_register_duplicate_username(self, client):
        await client.post("/auth/register", json={"username": "dupe", "password": "securepass123"})
        response = await client.post("/auth/register", json={"username": "dupe", "password": "securepass123"})
        assert response.status_code == 409

    async def test_register_short_password(self, client):
        response = await client.post("/auth/register", json={"username": "shortpw", "password": "short"})
        assert response.status_code == 422


class TestLogin:
    async def test_login_success_returns_access_token(self, client):
        await create_test_user(client, "loginuser", "securepass123")
        response = await client.post("/auth/login", json={
            "username": "loginuser",
            "password": "securepass123",
        })
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    async def test_login_sets_refresh_cookie(self, client):
        await create_test_user(client, "cookieuser", "securepass123")
        response = await client.post("/auth/login", json={
            "username": "cookieuser",
            "password": "securepass123",
        })
        assert "set-cookie" in response.headers
        cookie = response.headers["set-cookie"]
        assert "refresh_token=" in cookie
        assert "httponly" in cookie.lower()

    async def test_login_wrong_password(self, client):
        await create_test_user(client, "wrongpw", "securepass123")
        response = await client.post("/auth/login", json={
            "username": "wrongpw",
            "password": "wrongpassword",
        })
        assert response.status_code == 401

    async def test_login_nonexistent_user(self, client):
        response = await client.post("/auth/login", json={
            "username": "ghost",
            "password": "doesntmatter",
        })
        assert response.status_code == 401


class TestRefresh:
    async def _login_and_get_cookie(self, client, username="refreshuser", password="securepass123"):
        await create_test_user(client, username, password)
        response = await client.post("/auth/login", json={"username": username, "password": password})
        cookie_header = response.headers.get("set-cookie", "")
        for part in cookie_header.split(";"):
            if part.strip().startswith("refresh_token="):
                return part.strip().split("=", 1)[1]
        return None

    async def test_refresh_returns_new_access_token(self, client):
        raw_token = await self._login_and_get_cookie(client)
        assert raw_token is not None

        response = await client.post(
            "/auth/refresh",
            cookies={"refresh_token": raw_token},
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data

    async def test_refresh_rotates_token(self, client):
        raw_token = await self._login_and_get_cookie(client, "rotateuser", "securepass123")

        # First refresh — should work
        response = await client.post("/auth/refresh", cookies={"refresh_token": raw_token})
        assert response.status_code == 200

        # Replay old token — should fail (revoked)
        response = await client.post("/auth/refresh", cookies={"refresh_token": raw_token})
        assert response.status_code == 401

    async def test_refresh_no_cookie(self, client):
        response = await client.post("/auth/refresh")
        assert response.status_code == 401


class TestRateLimit:
    async def test_auth_rate_limit_blocks_after_threshold(self, client):
        for i in range(10):
            await client.post("/auth/register", json={
                "username": f"ratelimit{i}",
                "password": "securepass123",
            })

        response = await client.post("/auth/register", json={
            "username": "ratelimit_blocked",
            "password": "securepass123",
        })
        assert response.status_code == 429
        assert "retry-after" in response.headers
