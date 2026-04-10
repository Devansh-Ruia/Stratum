import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field


class SustainabilityLevel(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class TactilePriority(str, Enum):
    smooth = "smooth"
    textured = "textured"
    soft = "soft"
    rigid = "rigid"


class BriefIn(BaseModel):
    target_unit_cost: Decimal = Field(gt=0)
    production_deadline: date
    sustainability: SustainabilityLevel
    tactile_priority: TactilePriority


class BriefOut(BaseModel):
    id: uuid.UUID
    target_unit_cost: Decimal
    production_deadline: date
    sustainability: str
    tactile_priority: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SessionIn(BaseModel):
    brief_id: uuid.UUID


class MaterialSelectionOut(BaseModel):
    material_id: uuid.UUID
    selected_at: datetime

    model_config = {"from_attributes": True}


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    brief_id: uuid.UUID
    material_selections: list[MaterialSelectionOut] = []

    model_config = {"from_attributes": True}


class SelectIn(BaseModel):
    material_id: uuid.UUID


class SelectResponse(BaseModel):
    selection: MaterialSelectionOut
    advisor_response: str
