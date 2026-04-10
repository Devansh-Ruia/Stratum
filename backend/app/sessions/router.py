import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.models import User
from app.catalog.models import Material
from app.core.dependencies import get_current_user, get_db
from app.sessions.models import Brief, MaterialSelection, Session
from app.sessions.schemas import (
    BriefIn,
    BriefOut,
    SelectIn,
    SelectResponse,
    SessionIn,
    SessionOut,
)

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
):
    # Validate session ownership
    result = await db.execute(
        select(Session).where(Session.id == session_id, Session.user_id == user.id)
    )
    session = result.scalar_one_or_none()
    if session is None:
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

    return SelectResponse(
        selection=selection,
        advisor_response="Advisor not yet wired — check your brief manually.",
    )
