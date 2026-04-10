import uuid
from unittest.mock import AsyncMock, patch, MagicMock

from sqlalchemy.ext.asyncio import AsyncSession
from app.catalog.models import Material
from tests.conftest import create_user_and_auth


async def _seed_material(db_session: AsyncSession) -> Material:
    mat = Material(
        name="Test Material",
        tags=["test"],
        cost_per_unit=10.00,
        sustainability_score=5,
        tactile_type="smooth",
        description="Test material for testing",
        composition="100% test",
    )
    db_session.add(mat)
    await db_session.commit()
    await db_session.refresh(mat)
    return mat


async def _create_brief(client, headers) -> str:
    response = await client.post("/briefs", headers=headers, json={
        "target_unit_cost": 15.00,
        "production_deadline": "2026-06-01",
        "sustainability": "high",
        "tactile_priority": "textured",
    })
    return response.json()["id"]


class TestCreateBrief:
    async def test_create_brief(self, client):
        headers = await create_user_and_auth(client)
        response = await client.post("/briefs", headers=headers, json={
            "target_unit_cost": 15.00,
            "production_deadline": "2026-06-01",
            "sustainability": "high",
            "tactile_priority": "textured",
        })
        assert response.status_code == 201
        data = response.json()
        assert float(data["target_unit_cost"]) == 15.0
        assert data["sustainability"] == "high"
        assert "id" in data

    async def test_create_brief_invalid_sustainability(self, client):
        headers = await create_user_and_auth(client)
        response = await client.post("/briefs", headers=headers, json={
            "target_unit_cost": 15.00,
            "production_deadline": "2026-06-01",
            "sustainability": "extreme",
            "tactile_priority": "textured",
        })
        assert response.status_code == 422

    async def test_create_brief_requires_auth(self, client):
        response = await client.post("/briefs", json={
            "target_unit_cost": 15.00,
            "production_deadline": "2026-06-01",
            "sustainability": "high",
            "tactile_priority": "textured",
        })
        assert response.status_code == 401


class TestListBriefs:
    async def test_list_own_briefs_only(self, client):
        headers_a = await create_user_and_auth(client, "userA", "securepass123")
        headers_b = await create_user_and_auth(client, "userB", "securepass123")

        await client.post("/briefs", headers=headers_a, json={
            "target_unit_cost": 10.00, "production_deadline": "2026-06-01",
            "sustainability": "low", "tactile_priority": "smooth",
        })
        await client.post("/briefs", headers=headers_b, json={
            "target_unit_cost": 20.00, "production_deadline": "2026-07-01",
            "sustainability": "high", "tactile_priority": "rigid",
        })

        response = await client.get("/briefs", headers=headers_a)
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert float(data[0]["target_unit_cost"]) == 10.0


class TestGetBrief:
    async def test_get_own_brief(self, client):
        headers = await create_user_and_auth(client)
        create_resp = await client.post("/briefs", headers=headers, json={
            "target_unit_cost": 15.00, "production_deadline": "2026-06-01",
            "sustainability": "high", "tactile_priority": "textured",
        })
        brief_id = create_resp.json()["id"]

        response = await client.get(f"/briefs/{brief_id}", headers=headers)
        assert response.status_code == 200
        assert response.json()["id"] == brief_id

    async def test_cannot_get_other_users_brief(self, client):
        headers_a = await create_user_and_auth(client, "ownerA", "securepass123")
        headers_b = await create_user_and_auth(client, "snoopB", "securepass123")

        create_resp = await client.post("/briefs", headers=headers_a, json={
            "target_unit_cost": 15.00, "production_deadline": "2026-06-01",
            "sustainability": "high", "tactile_priority": "textured",
        })
        brief_id = create_resp.json()["id"]

        response = await client.get(f"/briefs/{brief_id}", headers=headers_b)
        assert response.status_code == 404

    async def test_get_nonexistent_brief(self, client):
        headers = await create_user_and_auth(client)
        response = await client.get(f"/briefs/{uuid.uuid4()}", headers=headers)
        assert response.status_code == 404


class TestCreateSession:
    async def test_create_session(self, client):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)

        response = await client.post("/sessions", headers=headers, json={"brief_id": brief_id})
        assert response.status_code == 201
        data = response.json()
        assert data["brief_id"] == brief_id
        assert data["material_selections"] == []

    async def test_create_session_with_other_users_brief(self, client):
        headers_a = await create_user_and_auth(client, "ownerC", "securepass123")
        headers_b = await create_user_and_auth(client, "thiefD", "securepass123")
        brief_id = await _create_brief(client, headers_a)

        response = await client.post("/sessions", headers=headers_b, json={"brief_id": brief_id})
        assert response.status_code == 404


class TestListSessions:
    async def test_list_own_sessions(self, client):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)
        await client.post("/sessions", headers=headers, json={"brief_id": brief_id})

        response = await client.get("/sessions", headers=headers)
        assert response.status_code == 200
        assert len(response.json()) == 1


class TestSelectMaterial:
    async def test_select_records_and_returns_advisor(self, client, db_session, fake_redis):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)
        session_resp = await client.post("/sessions", headers=headers, json={"brief_id": brief_id})
        session_id = session_resp.json()["id"]
        mat = await _seed_material(db_session)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="Material looks good.")]

        with patch("app.advisor.brief_cop.anthropic_client") as mock_client:
            mock_client.messages.create = AsyncMock(return_value=mock_response)

            response = await client.post(
                f"/sessions/{session_id}/select",
                headers=headers,
                json={"material_id": str(mat.id)},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["selection"]["material_id"] == str(mat.id)
        assert "advisor_response" in data

    async def test_select_on_other_users_session(self, client, db_session):
        headers_a = await create_user_and_auth(client, "selectOwner", "securepass123")
        headers_b = await create_user_and_auth(client, "selectThief", "securepass123")
        brief_id = await _create_brief(client, headers_a)
        session_resp = await client.post("/sessions", headers=headers_a, json={"brief_id": brief_id})
        session_id = session_resp.json()["id"]
        mat = await _seed_material(db_session)

        response = await client.post(
            f"/sessions/{session_id}/select",
            headers=headers_b,
            json={"material_id": str(mat.id)},
        )
        assert response.status_code == 404

    async def test_select_nonexistent_material(self, client):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)
        session_resp = await client.post("/sessions", headers=headers, json={"brief_id": brief_id})
        session_id = session_resp.json()["id"]

        response = await client.post(
            f"/sessions/{session_id}/select",
            headers=headers,
            json={"material_id": str(uuid.uuid4())},
        )
        assert response.status_code == 404


class TestSelectWithAdvisor:
    async def test_select_returns_real_advisor_response(self, client, db_session, fake_redis):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)
        session_resp = await client.post("/sessions", headers=headers, json={"brief_id": brief_id})
        session_id = session_resp.json()["id"]
        mat = await _seed_material(db_session)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="Sustainability score of 5 is below your high target.")]

        with patch("app.advisor.brief_cop.anthropic_client") as mock_client:
            mock_client.messages.create = AsyncMock(return_value=mock_response)

            response = await client.post(
                f"/sessions/{session_id}/select",
                headers=headers,
                json={"material_id": str(mat.id)},
            )

        assert response.status_code == 200
        data = response.json()
        assert "Sustainability score" in data["advisor_response"]

    async def test_select_succeeds_even_when_advisor_fails(self, client, db_session, fake_redis):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)
        session_resp = await client.post("/sessions", headers=headers, json={"brief_id": brief_id})
        session_id = session_resp.json()["id"]
        mat = await _seed_material(db_session)

        with patch("app.advisor.brief_cop.anthropic_client") as mock_client:
            mock_client.messages.create = AsyncMock(side_effect=Exception("API down"))

            response = await client.post(
                f"/sessions/{session_id}/select",
                headers=headers,
                json={"material_id": str(mat.id)},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["selection"]["material_id"] == str(mat.id)
        assert "Couldn't reach the advisor" in data["advisor_response"]

    async def test_select_with_advisor_rate_limit(self, client, db_session, fake_redis):
        headers = await create_user_and_auth(client)
        brief_id = await _create_brief(client, headers)
        session_resp = await client.post("/sessions", headers=headers, json={"brief_id": brief_id})
        session_id = session_resp.json()["id"]
        mat = await _seed_material(db_session)

        # Simulate hitting the rate limit
        from app.core.security import decode_access_token
        token = headers["Authorization"].split(" ")[1]
        user_id = decode_access_token(token)["sub"]
        await fake_redis.set(f"ratelimit:stingy:advisor:{user_id}", "21")
        await fake_redis.expire(f"ratelimit:stingy:advisor:{user_id}", 60)

        response = await client.post(
            f"/sessions/{session_id}/select",
            headers=headers,
            json={"material_id": str(mat.id)},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["selection"]["material_id"] == str(mat.id)
        assert "cooling down" in data["advisor_response"]
