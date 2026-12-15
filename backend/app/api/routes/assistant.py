import json
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import MAX_ASSISTANT_HISTORY_MESSAGES, settings
from app.database.connection import get_db
from app.models import Conversation as ConversationModel
from app.services.groq import (
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
    generate_marketing_content,
)
from app.services.dataset_context import build_dataset_context, resolve_dataset_context

router = APIRouter()

ContentTask = Literal[
    "social_caption",
    "promotional_content",
    "product_description",
    "marketing_email",
    "seasonal_content",
    "business_announcement",
    "hashtags_ideas",
]
ContentPlatform = Literal[
    "Instagram",
    "Facebook",
    "LinkedIn",
    "X",
    "WhatsApp",
    "TikTok",
    "Email",
    "Website",
    "Other",
]
ContentTone = Literal[
    "Professional",
    "Friendly",
    "Persuasive",
    "Playful",
    "Empathetic",
    "Authoritative",
]


class ContentGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    prompt: str = Field(min_length=1, max_length=4000)
    task: ContentTask
    platform: ContentPlatform = "Instagram"
    tone: ContentTone = "Friendly"
    business_type: str | None = Field(default=None, max_length=160)
    product: str | None = Field(default=None, max_length=200)
    product_details: str | None = Field(default=None, max_length=2000)
    target_audience: str | None = Field(default=None, max_length=300)
    objective: str | None = Field(default=None, max_length=500)
    dataset_version_id: int | None = Field(default=None, ge=1)

    @field_validator(
        "business_type",
        "product",
        "product_details",
        "target_audience",
        "objective",
    )
    @classmethod
    def trim_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("prompt")
    @classmethod
    def require_prompt(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Prompt must not be blank")
        return cleaned


class AssistantMessage(BaseModel):
    id: int
    conversation_id: UUID
    title: str
    role: Literal["user", "assistant"]
    content: str
    generation_metadata: dict[str, Any] | None = None
    is_ai_generated: bool
    created_at: datetime


class AssistantThreadSummary(BaseModel):
    conversation_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int
    last_message: str


class AssistantThreadPage(BaseModel):
    items: list[AssistantThreadSummary]
    limit: int
    offset: int
    has_more: bool


class GenerateContentResponse(BaseModel):
    conversation_id: UUID
    title: str
    user_message: AssistantMessage
    assistant_message: AssistantMessage
    model: str


class RegenerateContentResponse(BaseModel):
    conversation_id: UUID
    assistant_message: AssistantMessage
    model: str


def _metadata(record: ConversationModel) -> dict[str, Any] | None:
    if not record.generation_metadata:
        return None
    try:
        value = json.loads(record.generation_metadata)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _message(record: ConversationModel) -> AssistantMessage:
    if record.thread_id is None:
        raise ValueError("Assistant conversation message has no thread identifier")
    return AssistantMessage(
        id=record.id,
        conversation_id=UUID(record.thread_id),
        title=record.title,
        role=record.role,
        content=record.content,
        generation_metadata=_metadata(record),
        is_ai_generated=record.is_ai_generated,
        created_at=_as_utc(record.created_at),
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _find_thread(db: Session, conversation_id: UUID) -> list[ConversationModel]:
    records = (
        db.query(ConversationModel)
        .filter(
            ConversationModel.thread_id == str(conversation_id),
            ConversationModel.is_demo.is_(False),
        )
        .order_by(ConversationModel.id.asc())
        .all()
    )
    if not records:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return records


def _store_message(
    db: Session,
    *,
    conversation_id: UUID,
    title: str,
    role: Literal["user", "assistant"],
    content: str,
    metadata: dict[str, Any] | None = None,
    is_ai_generated: bool = False,
    dataset_version_id: int | None = None,
) -> ConversationModel:
    record = ConversationModel(
        title=title,
        role=role,
        content=content,
        thread_id=str(conversation_id),
        generation_metadata=json.dumps(metadata, ensure_ascii=False) if metadata else None,
        is_ai_generated=is_ai_generated,
        is_demo=False,
        dataset_version_id=dataset_version_id,
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not save the assistant conversation",
        ) from exc
    db.refresh(record)
    return record


async def _generate(
    request: ContentGenerationRequest,
    conversation_history: list[dict[str, str]],
) -> str:
    return await generate_marketing_content(
        task=request.task,
        prompt=request.prompt,
        business_type=request.business_type,
        product=request.product,
        product_details=request.product_details,
        target_audience=request.target_audience,
        platform=request.platform,
        tone=request.tone,
        objective=request.objective,
        conversation_history=conversation_history,
    )


async def _generate_or_raise(
    request: ContentGenerationRequest,
    conversation_id: UUID,
    conversation_history: list[dict[str, str]],
) -> str:
    try:
        return await _generate(request, conversation_history)
    except GroqUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
            headers={"X-Conversation-ID": str(conversation_id)},
        ) from exc
    except GroqTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
            headers={"X-Conversation-ID": str(conversation_id)},
        ) from exc
    except GroqResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
            headers={"X-Conversation-ID": str(conversation_id)},
        ) from exc


def _request_from_metadata(
    metadata: dict[str, Any] | None,
    conversation_id: UUID,
    prompt: str,
) -> ContentGenerationRequest:
    if metadata is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This message does not contain content-generation settings to retry",
        )
    try:
        return ContentGenerationRequest.model_validate({
            **metadata,
            "conversation_id": str(conversation_id),
            "prompt": prompt,
        })
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Saved content-generation settings are invalid and cannot be reused",
        ) from exc


def _first_thread_message(
    db: Session,
    conversation_id: UUID,
) -> ConversationModel:
    record = (
        db.query(ConversationModel)
        .filter(
            ConversationModel.thread_id == str(conversation_id),
            ConversationModel.is_demo.is_(False),
        )
        .order_by(ConversationModel.id.asc())
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return record


def _recent_thread_messages(
    db: Session,
    conversation_id: UUID,
    *,
    before_message_id: int | None = None,
) -> list[ConversationModel]:
    query = db.query(ConversationModel).filter(
        ConversationModel.thread_id == str(conversation_id),
        ConversationModel.is_demo.is_(False),
    )
    if before_message_id is not None:
        query = query.filter(ConversationModel.id < before_message_id)
    records = (
        query
        .order_by(ConversationModel.id.desc())
        .limit(MAX_ASSISTANT_HISTORY_MESSAGES)
        .all()
    )
    return list(reversed(records))


def _generation_history(
    records: list[ConversationModel],
) -> list[dict[str, str]]:
    messages = []
    for record in records:
        if (
            record.role not in {"user", "assistant"}
            or not isinstance(record.content, str)
            or not record.content.strip()
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Conversation history contains a malformed message.",
            )
        messages.append({"role": record.role, "content": record.content})
    return messages


@router.get("/assistant/conversations", response_model=AssistantThreadPage)
def list_assistant_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
) -> AssistantThreadPage:
    clean_search = search.strip() if search else ""
    matching_threads = None
    if clean_search:
        escaped_search = (
            clean_search.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        search_pattern = f"%{escaped_search}%"
        matching_threads = (
            db.query(ConversationModel.thread_id.label("thread_id"))
            .filter(
                ConversationModel.thread_id.is_not(None),
                ConversationModel.is_demo.is_(False),
                or_(
                    ConversationModel.title.ilike(search_pattern, escape="\\"),
                    ConversationModel.content.ilike(search_pattern, escape="\\"),
                ),
            )
            .distinct()
            .subquery()
        )

    grouped_threads = db.query(
        ConversationModel.thread_id.label("thread_id"),
        func.min(ConversationModel.id).label("first_message_id"),
        func.max(ConversationModel.id).label("last_message_id"),
        func.count(ConversationModel.id).label("message_count"),
    ).filter(
        ConversationModel.thread_id.is_not(None),
        ConversationModel.is_demo.is_(False),
    )
    if matching_threads is not None:
        grouped_threads = grouped_threads.filter(
            ConversationModel.thread_id.in_(
                db.query(matching_threads.c.thread_id)
            )
        )
    page_rows = (
        grouped_threads
        .group_by(ConversationModel.thread_id)
        .order_by(func.max(ConversationModel.id).desc())
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    has_more = len(page_rows) > limit
    page_rows = page_rows[:limit]
    message_ids = {
        message_id
        for row in page_rows
        for message_id in (row.first_message_id, row.last_message_id)
    }
    messages_by_id = {
        record.id: record
        for record in db.query(ConversationModel)
        .filter(ConversationModel.id.in_(message_ids))
        .all()
    } if message_ids else {}
    summaries = []
    for row in page_rows:
        first_record = messages_by_id[row.first_message_id]
        last_record = messages_by_id[row.last_message_id]
        summaries.append(AssistantThreadSummary(
            conversation_id=UUID(row.thread_id),
            title=first_record.title,
            created_at=_as_utc(first_record.created_at),
            updated_at=_as_utc(last_record.created_at),
            message_count=row.message_count,
            last_message=last_record.content[:240],
        ))
    return AssistantThreadPage(
        items=summaries,
        limit=limit,
        offset=offset,
        has_more=has_more,
    )


@router.get(
    "/assistant/conversations/{conversation_id}",
    response_model=list[AssistantMessage],
)
def get_assistant_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
) -> list[AssistantMessage]:
    return [_message(record) for record in _find_thread(db, conversation_id)]


@router.post(
    "/assistant/generate",
    response_model=GenerateContentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_content(
    payload: ContentGenerationRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> GenerateContentResponse:
    context_version = resolve_dataset_context(db, dataset_version_id=payload.dataset_version_id)
    if payload.dataset_version_id is not None and context_version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    dataset_context = build_dataset_context(
        db,
        context_version.id if context_version is not None else None,
    )
    grounded_details = json.dumps(
        dataset_context,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if payload.product_details:
        grounded_details = payload.product_details + "\nDataset context:\n" + grounded_details
    payload = payload.model_copy(update={
        "product_details": grounded_details,
        "dataset_version_id": context_version.id if context_version is not None else payload.dataset_version_id,
    })

    if payload.conversation_id is None:
        conversation_id = uuid4()
        title = payload.prompt[:157].rstrip()
        if len(payload.prompt) > 157:
            title = f"{title}..."
        conversation_history: list[dict[str, str]] = []
    else:
        conversation_id = payload.conversation_id
        first_record = _first_thread_message(db, conversation_id)
        title = first_record.title
        conversation_history = _generation_history(
            _recent_thread_messages(db, conversation_id)
        )

    metadata = payload.model_dump(
        exclude={"conversation_id", "prompt"},
        exclude_none=True,
    )
    user_message = _store_message(
        db,
        conversation_id=conversation_id,
        title=title,
        role="user",
        content=payload.prompt,
        metadata=metadata,
        dataset_version_id=payload.dataset_version_id,
    )
    response.headers["X-Conversation-ID"] = str(conversation_id)
    generated = await _generate_or_raise(
        payload,
        conversation_id,
        conversation_history,
    )
    assistant_message = _store_message(
        db,
        conversation_id=conversation_id,
        title=title,
        role="assistant",
        content=generated,
        metadata=metadata,
        is_ai_generated=True,
        dataset_version_id=payload.dataset_version_id,
    )
    return GenerateContentResponse(
        conversation_id=conversation_id,
        title=title,
        user_message=_message(user_message),
        assistant_message=_message(assistant_message),
        model=getattr(generated, "model", settings.groq_model),
    )


@router.post(
    "/assistant/conversations/{conversation_id}/regenerate",
    response_model=RegenerateContentResponse,
)
async def regenerate_content(
    conversation_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
) -> RegenerateContentResponse:
    first_record = _first_thread_message(db, conversation_id)
    latest_user_message = (
        db.query(ConversationModel)
        .filter(
            ConversationModel.thread_id == str(conversation_id),
            ConversationModel.is_demo.is_(False),
            ConversationModel.role == "user",
        )
        .order_by(ConversationModel.id.desc())
        .first()
    )
    if latest_user_message is None:
        raise HTTPException(status_code=409, detail="This conversation has no prompt to regenerate")
    conversation_history = _generation_history(
        _recent_thread_messages(
            db,
            conversation_id,
            before_message_id=latest_user_message.id,
        )
    )
    request = _request_from_metadata(
        _metadata(latest_user_message),
        conversation_id,
        latest_user_message.content,
    )
    response.headers["X-Conversation-ID"] = str(conversation_id)
    generated = await _generate_or_raise(
        request,
        conversation_id,
        conversation_history,
    )
    assistant_message = _store_message(
        db,
        conversation_id=conversation_id,
        title=first_record.title,
        role="assistant",
        content=generated,
        metadata=request.model_dump(exclude={"conversation_id", "prompt"}, exclude_none=True),
        is_ai_generated=True,
    )
    return RegenerateContentResponse(
        conversation_id=conversation_id,
        assistant_message=_message(assistant_message),
        model=getattr(generated, "model", settings.groq_model),
    )
