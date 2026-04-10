import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, get_current_user
from app.core.rate_limit import catalog_rate_limit
from app.auth.models import User
from app.catalog.models import Material
from app.catalog.schemas import MaterialOut

router = APIRouter(prefix="/materials", tags=["catalog"])


@router.get("", response_model=list[MaterialOut])
async def list_materials(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    _rate=Depends(catalog_rate_limit),
):
    request.state.user_id = str(user.id)
    result = await db.execute(select(Material))
    return result.scalars().all()


@router.get("/{material_id}", response_model=MaterialOut)
async def get_material(
    material_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    _rate=Depends(catalog_rate_limit),
):
    request.state.user_id = str(user.id)
    result = await db.execute(select(Material).where(Material.id == material_id))
    material = result.scalar_one_or_none()
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Material not found")
    return material
