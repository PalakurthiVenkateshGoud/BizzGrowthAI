from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import get_db
from app.models import Customer, FollowUp as FollowUpModel, Lead
from app.schemas.entities import FollowUp, FollowUpCreate, FollowUpUpdate
from app.services.groq import (
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
    generate_follow_up_draft,
    groq_status,
)
from app.services.dataset_context import resolve_dataset_context

router = APIRouter()
FollowUpStatus = Literal["pending", "completed", "overdue", "cancelled"]


class FollowUpDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: str = Field(
        default="Check in and offer a helpful next step",
        min_length=1,
        max_length=500,
    )

    @field_validator("goal")
    @classmethod
    def validate_goal(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Goal must not be blank")
        return cleaned


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _sync_overdue_statuses(db: Session) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    records = db.query(FollowUpModel).filter(
        FollowUpModel.status.in_(("pending", "overdue"))
    ).all()
    changed = False
    for record in records:
        expected_status = "overdue" if record.due_at < now else "pending"
        if record.status != expected_status:
            record.status = expected_status
            changed = True
    if changed:
        db.commit()


def _validate_references(
    db: Session,
    lead_id: int | None,
    customer_id: int | None,
) -> None:
    if lead_id is not None and db.get(Lead, lead_id) is None:
        raise HTTPException(status_code=422, detail="The selected lead does not exist")
    if customer_id is not None and db.get(Customer, customer_id) is None:
        raise HTTPException(status_code=422, detail="The selected customer does not exist")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The follow-up conflicts with existing data",
        ) from exc


@router.get("/follow-ups/ollama/status", include_in_schema=False)
@router.get("/follow-ups/groq/status")
async def get_ai_provider_status() -> dict[str, Any]:
    return await groq_status()


@router.get("/follow-ups", response_model=list[FollowUp])
def list_follow_ups(
    db: Session = Depends(get_db),
    dataset_version_id: int | None = Query(default=None, ge=1),
    demo: bool | None = Query(default=None, description="Filter demo records"),
    status_filter: FollowUpStatus | None = Query(default=None, alias="status"),
    due_after: datetime | None = None,
    due_before: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[FollowUpModel]:
    _sync_overdue_statuses(db)
    query = db.query(FollowUpModel)
    context = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and context is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    if context is not None:
        query = query.filter(FollowUpModel.dataset_version_id == context.id)
    if demo is not None:
        query = query.filter(FollowUpModel.is_demo == demo)
    if status_filter is not None:
        query = query.filter(FollowUpModel.status == status_filter)
    if due_after is not None:
        query = query.filter(FollowUpModel.due_at >= _naive_utc(due_after))
    if due_before is not None:
        query = query.filter(FollowUpModel.due_at <= _naive_utc(due_before))
    return query.order_by(FollowUpModel.due_at.asc()).offset(offset).limit(limit).all()


@router.post(
    "/follow-ups",
    response_model=FollowUp,
    status_code=status.HTTP_201_CREATED,
)
def create_follow_up(
    payload: FollowUpCreate,
    db: Session = Depends(get_db),
) -> FollowUpModel:
    _validate_references(db, payload.lead_id, payload.customer_id)
    record = FollowUpModel(
        **payload.model_dump(exclude={"due_at"}),
        due_at=_naive_utc(payload.due_at),
    )
    context = resolve_dataset_context(db)
    if context is not None:
        record.dataset_version_id = context.id
    if record.status in {"pending", "overdue"}:
        record.status = (
            "overdue"
            if record.due_at < datetime.now(timezone.utc).replace(tzinfo=None)
            else "pending"
        )
    db.add(record)
    _commit(db)
    db.refresh(record)
    return record


@router.get("/follow-ups/{record_id}", response_model=FollowUp)
def get_follow_up(
    record_id: int,
    db: Session = Depends(get_db),
) -> FollowUpModel:
    record = db.get(FollowUpModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    return record


@router.patch("/follow-ups/{record_id}", response_model=FollowUp)
def update_follow_up(
    record_id: int,
    payload: FollowUpUpdate,
    db: Session = Depends(get_db),
) -> FollowUpModel:
    record = db.get(FollowUpModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    changes = payload.model_dump(exclude_unset=True)
    _validate_references(
        db,
        changes.get("lead_id", record.lead_id),
        changes.get("customer_id", record.customer_id),
    )
    if "due_at" in changes and changes["due_at"] is not None:
        changes["due_at"] = _naive_utc(changes["due_at"])
    for field, value in changes.items():
        setattr(record, field, value)
    if record.status in {"pending", "overdue"}:
        record.status = (
            "overdue"
            if record.due_at < datetime.now(timezone.utc).replace(tzinfo=None)
            else "pending"
        )
    if "message" in changes:
        record.ai_generated = False
    _commit(db)
    db.refresh(record)
    return record


@router.delete("/follow-ups/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_follow_up(
    record_id: int,
    db: Session = Depends(get_db),
) -> None:
    record = db.get(FollowUpModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    db.delete(record)
    _commit(db)


@router.post("/follow-ups/{record_id}/draft", response_model=FollowUp)
async def generate_follow_up_message(
    record_id: int,
    payload: FollowUpDraftRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> FollowUpModel:
    record = db.get(FollowUpModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    if record.lead_id is None:
        raise HTTPException(
            status_code=422,
            detail="AI drafts are currently available for lead follow-ups only",
        )
    lead = db.get(Lead, record.lead_id)
    if lead is None:
        raise HTTPException(status_code=409, detail="The linked lead no longer exists")

    try:
        draft = await generate_follow_up_draft(lead, record.channel, payload.goal.strip())
    except GroqUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GroqTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except GroqResponseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    model = getattr(draft, "model", settings.groq_model)
    response.headers["X-Groq-Model"] = model
    response.headers["X-Ollama-Model"] = model
    record.message = draft
    record.ai_generated = True
    _commit(db)
    db.refresh(record)
    return record
