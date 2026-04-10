import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.models import Material
from tests.conftest import create_user_and_auth


async def _seed_material(db_session: AsyncSession, **overrides) -> Material:
    defaults = {
        "name": "Test Leather",
        "tags": ["leather", "premium"],
        "cost_per_unit": 12.50,
        "sustainability_score": 6,
        "tactile_type": "smooth",
        "description": "A fine leather for testing",
        "composition": "100% test material",
    }
    defaults.update(overrides)
    mat = Material(**defaults)
    db_session.add(mat)
    await db_session.commit()
    await db_session.refresh(mat)
    return mat


class TestListMaterials:
    async def test_returns_materials(self, client, db_session):
        headers = await create_user_and_auth(client)
        await _seed_material(db_session, name="Leather A")
        await _seed_material(db_session, name="Leather B")

        response = await client.get("/materials", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    async def test_returns_projected_fields_only(self, client, db_session):
        headers = await create_user_and_auth(client)
        await _seed_material(db_session)

        response = await client.get("/materials", headers=headers)
        item = response.json()[0]
        assert "name" in item
        assert "thumbnail_url" in item
        assert "cost_per_unit" in item
        assert "description" not in item
        assert "composition" not in item

    async def test_thumbnail_url_is_computed(self, client, db_session):
        headers = await create_user_and_auth(client)
        mat = await _seed_material(db_session)

        response = await client.get("/materials", headers=headers)
        item = response.json()[0]
        assert str(mat.id) in item["thumbnail_url"]
        assert item["thumbnail_url"].endswith("/albedo.png")

    async def test_requires_auth(self, client):
        response = await client.get("/materials")
        assert response.status_code == 401


class TestGetMaterial:
    async def test_returns_single_material(self, client, db_session):
        headers = await create_user_and_auth(client)
        mat = await _seed_material(db_session)

        response = await client.get(f"/materials/{mat.id}", headers=headers)
        assert response.status_code == 200
        assert response.json()["name"] == "Test Leather"

    async def test_404_for_missing_material(self, client, db_session):
        headers = await create_user_and_auth(client)
        response = await client.get(f"/materials/{uuid.uuid4()}", headers=headers)
        assert response.status_code == 404
