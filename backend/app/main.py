from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.redis import init_redis, close_redis


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_redis()
    yield
    await close_redis()


def create_app() -> FastAPI:
    app = FastAPI(title="Stratum", version="0.1.0", lifespan=lifespan)

    from app.auth.router import router as auth_router
    from app.catalog.router import router as catalog_router
    from app.sessions.router import router as sessions_router
    app.include_router(auth_router)
    app.include_router(catalog_router)
    app.include_router(sessions_router)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    # Texture static files — no auth, mounted at /textures
    app.mount("/textures", StaticFiles(directory="textures"), name="textures")

    return app


app = create_app()
