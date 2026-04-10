import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.advisor.brief_cop import BriefCop, FALLBACK_RESPONSE, RATE_LIMIT_RESPONSE
from app.auth.models import User
from app.catalog.models import Material
from app.core.dependencies import get_current_user, get_db, get_redis
from app.sessions.models import Brief, MaterialSelection, Session
from app.sessions.schemas import (
    BriefIn,
    BriefOut,
    SelectIn,
    SelectResponse,
    SessionIn,
    SessionOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["sessions"])


# ── Brief endpoints ──


@router.post("/briefs", response_model=BriefOut, status_code=status.HTTP_201_CREATED)
async def create_brief(
    body: BriefIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brief = Brief(
        user_id=user.id,
        target_unit_cost=body.target_unit_cost,
        production_deadline=body.production_deadline,
        sustainability=body.sustainability.value,
        tactile_priority=body.tactile_priority.value,
    )
    db.add(brief)
    await db.commit()
    await db.refresh(brief)
    return brief


@router.get("/briefs", response_model=list[BriefOut])
async def list_briefs(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(select(Brief).where(Brief.user_id == user.id))
    return result.scalars().all()


@router.get("/briefs/{brief_id}", response_model=BriefOut)
async def get_brief(
    brief_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Brief).where(Brief.id == brief_id, Brief.user_id == user.id)
    )
    brief = result.scalar_one_or_none()
    if brief is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brief not found")
    return brief


# ── Session endpoints ──


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: SessionIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Validate the brief exists and belongs to the current user
    result = await db.execute(
        select(Brief).where(Brief.id == body.brief_id, Brief.user_id == user.id)
    )
    brief = result.scalar_one_or_none()
    if brief is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brief not found")

    session = Session(user_id=user.id, brief_id=body.brief_id)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return SessionOut(
        id=session.id,
        created_at=session.created_at,
        brief_id=session.brief_id,
        material_selections=[],
    )


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Session)
        .where(Session.user_id == user.id)
        .options(selectinload(Session.material_selections))
    )
    return result.scalars().all()


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Session)
        .where(Session.id == session_id, Session.user_id == user.id)
        .options(selectinload(Session.material_selections))
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return session


# ── Select endpoint ──


@router.post("/sessions/{session_id}/select", response_model=SelectResponse)
async def select_material(
    session_id: uuid.UUID,
    body: SelectIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    redis=Depends(get_redis),
):
    # Validate session ownership
    result = await db.execute(
        select(Session).where(Session.id == session_id, Session.user_id == user.id)
    )
    session_obj = result.scalar_one_or_none()
    if session_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    # Validate material exists
    result = await db.execute(select(Material).where(Material.id == body.material_id))
    material = result.scalar_one_or_none()
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Material not found")

    selection = MaterialSelection(session_id=session_id, material_id=body.material_id)
    db.add(selection)
    await db.commit()
    await db.refresh(selection)

    # Advisor call — best effort, never blocks the selection
    advisor_response = FALLBACK_RESPONSE

    advisor_key = f"ratelimit:stingy:advisor:{user.id}"
    advisor_count = await redis.incr(advisor_key)
    if advisor_count == 1:
        await redis.expire(advisor_key, 60)

    if advisor_count > 20:
        logger.info("BriefCop rate limited for user=%s", user.id)
        advisor_response = RATE_LIMIT_RESPONSE
    else:
        # Fetch full brief and material for Claude context
        brief_result = await db.execute(
            select(Brief).where(Brief.id == session_obj.brief_id)
        )
        brief = brief_result.scalar_one()

        mat_full_result = await db.execute(
            select(Material).where(Material.id == body.material_id)
        )
        mat_full = mat_full_result.scalar_one()

        advisor_response = await BriefCop.evaluate(brief, mat_full)

    return SelectResponse(
        selection=selection,
        advisor_response=advisor_response,
    )
