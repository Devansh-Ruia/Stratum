"""Seeds the material catalog from seed_materials.json.

Validates that each material has a corresponding texture directory
in assets/textures/{material_id}/ with all 4 required PBR maps
before inserting. Skips materials with missing textures.

Idempotent — safe to re-run (uses INSERT ON CONFLICT DO UPDATE).
"""
import asyncio
import json
import logging
import sys
import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.config import settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

REQUIRED_TEXTURE_FILES = {"albedo.png", "roughness.png", "metallic.png", "normal.png"}
TEXTURE_BASE_DIR = Path(__file__).parent.parent / "assets" / "textures"
SEED_FILE = Path(__file__).parent / "seed_materials.json"


def validate_textures(material_id: str) -> list[str]:
    texture_dir = TEXTURE_BASE_DIR / material_id
    if not texture_dir.is_dir():
        return [f"directory {texture_dir} does not exist"]
    missing = []
    for filename in REQUIRED_TEXTURE_FILES:
        if not (texture_dir / filename).is_file():
            missing.append(str(texture_dir / filename))
    return missing


async def seed():
    if not SEED_FILE.exists():
        logger.error(f"Seed file not found: {SEED_FILE}")
        sys.exit(1)

    with open(SEED_FILE) as f:
        materials = json.load(f)

    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    inserted = 0
    skipped = 0

    async with session_factory() as session:
        for mat in materials:
            mat_id = mat["id"]
            missing = validate_textures(mat_id)
            if missing:
                logger.error(f"SKIPPING material '{mat['name']}' (id={mat_id}) — missing textures: {missing}")
                skipped += 1
                continue

            await session.execute(
                text("""
                    INSERT INTO materials (id, name, tags, cost_per_unit, sustainability_score,
                                           tactile_type, description, composition, created_at)
                    VALUES (:id, :name, :tags, :cost_per_unit, :sustainability_score,
                            :tactile_type, :description, :composition, NOW())
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        tags = EXCLUDED.tags,
                        cost_per_unit = EXCLUDED.cost_per_unit,
                        sustainability_score = EXCLUDED.sustainability_score,
                        tactile_type = EXCLUDED.tactile_type,
                        description = EXCLUDED.description,
                        composition = EXCLUDED.composition
                """),
                {
                    "id": mat_id,
                    "name": mat["name"],
                    "tags": mat["tags"],
                    "cost_per_unit": mat["cost_per_unit"],
                    "sustainability_score": mat["sustainability_score"],
                    "tactile_type": mat["tactile_type"],
                    "description": mat["description"],
                    "composition": mat["composition"],
                },
            )
            inserted += 1

        await session.commit()

    await engine.dispose()
    logger.info(f"Seeding complete: {inserted} inserted, {skipped} skipped")


if __name__ == "__main__":
    asyncio.run(seed())
