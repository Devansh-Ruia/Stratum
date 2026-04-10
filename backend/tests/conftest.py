import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from fakeredis.aioredis import FakeRedis

from app.database import Base
from app.core.dependencies import get_db, get_redis

# Import all models so Base.metadata registers them
import app.auth.models  # noqa: F401
import app.catalog.models  # noqa: F401
import app.sessions.models  # noqa: F401

# Test database — created by infra/init.sql
TEST_DATABASE_URL = "postgresql+asyncpg://stratum:stratum_dev@localhost:5432/stratum_test"


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def test_engine():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(test_engine):
    session_factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    # Clean all tables after each test
    async with test_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())


@pytest_asyncio.fixture
async def fake_redis():
    r = FakeRedis(decode_responses=True)
    yield r
    await r.flushall()


@pytest_asyncio.fixture
async def client(db_session, fake_redis):
    # Import here to avoid circular imports and ensure models are loaded
    from app.main import create_app

    app = create_app()

    async def override_get_db():
        yield db_session

    async def override_get_redis():
        return fake_redis

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# ── Test helpers ──

async def create_test_user(client: AsyncClient, username: str = "testuser", password: str = "testpass123") -> dict:
    response = await client.post("/auth/register", json={"username": username, "password": password})
    return response.json()


async def get_auth_headers(client: AsyncClient, username: str = "testuser", password: str = "testpass123") -> dict:
    response = await client.post("/auth/login", json={"username": username, "password": password})
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def create_user_and_auth(client: AsyncClient, username: str = "testuser", password: str = "testpass123") -> dict:
    """Register a user and return auth headers."""
    await create_test_user(client, username, password)
    return await get_auth_headers(client, username, password)
