import uuid
from decimal import Decimal

from pydantic import BaseModel, computed_field

from app.config import settings


class MaterialOut(BaseModel):
    id: uuid.UUID
    name: str
    tags: list[str] | None
    cost_per_unit: Decimal | None
    sustainability_score: int | None
    tactile_type: str | None

    model_config = {"from_attributes": True}

    @computed_field
    @property
    def thumbnail_url(self) -> str:
        return f"{settings.texture_base_url}/{self.id}/albedo.png"
