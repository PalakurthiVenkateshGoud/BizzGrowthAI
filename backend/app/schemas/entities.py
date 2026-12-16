import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator
from app.core.config import MAX_CONVERSATION_CONTENT_LENGTH


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


LeadStatus = Literal["new", "contacted", "interested", "converted", "lost"]


class LeadBase(ORMModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    source: str = Field(min_length=1, max_length=80)
    status: LeadStatus = "new"
    engagement_score: int = Field(default=50, ge=0, le=100)
    score: int = Field(default=0, ge=0, le=100)
    classification: Literal["Hot", "Warm", "Cold"] = "Cold"
    conversion_probability: float | None = Field(default=None, ge=0, le=1)
    is_demo: bool = False
    is_training_sample: bool = False


class LeadCreate(ORMModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    source: str = Field(min_length=1, max_length=80)
    status: LeadStatus = "new"
    engagement_score: int = Field(default=50, ge=0, le=100)
    is_demo: bool = False


class LeadUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    source: str | None = Field(default=None, min_length=1, max_length=80)
    status: LeadStatus | None = None
    engagement_score: int | None = Field(default=None, ge=0, le=100)
    is_demo: bool | None = None


class Lead(LeadBase):
    id: int
    created_at: datetime
    updated_at: datetime


class CustomerBase(ORMModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    segment: str = Field(default="New", max_length=80)
    lifetime_value: float = Field(default=0, ge=0)
    sentiment: Literal["Positive", "Neutral", "Negative"] = "Neutral"
    is_demo: bool = False


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    segment: str | None = Field(default=None, max_length=80)
    lifetime_value: float | None = Field(default=None, ge=0)
    sentiment: Literal["Positive", "Neutral", "Negative"] | None = None
    is_demo: bool | None = None


class Customer(CustomerBase):
    id: int
    created_at: datetime
    updated_at: datetime


TransactionStatus = Literal["completed", "pending", "refunded", "cancelled"]


class TransactionCreate(ORMModel):
    reference: str = Field(min_length=1, max_length=100)
    customer_id: int = Field(ge=1)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="USD", min_length=3, max_length=3, pattern="^[A-Z]{3}$")
    status: TransactionStatus = "completed"
    occurred_at: datetime
    description: str | None = Field(default=None, max_length=255)
    dataset_version_id: int | None = Field(default=None, ge=1)


class TransactionUpdate(ORMModel):
    customer_id: int | None = Field(default=None, ge=1)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern="^[A-Z]{3}$")
    status: TransactionStatus | None = None
    occurred_at: datetime | None = None
    description: str | None = Field(default=None, max_length=255)


class Transaction(ORMModel):
    id: int
    reference: str
    customer_id: int
    amount: Decimal
    currency: str
    status: TransactionStatus
    occurred_at: datetime
    description: str | None
    is_demo: bool
    dataset_version_id: int | None
    created_at: datetime


class ProductBase(ORMModel):
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=5000)
    price: float = Field(gt=0)
    in_stock: bool = True
    is_demo: bool = False


class ProductCreate(ProductBase):
    pass


class ProductUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=5000)
    price: float | None = Field(default=None, gt=0)
    in_stock: bool | None = None
    is_demo: bool | None = None


class Product(ProductBase):
    id: int
    created_at: datetime
    updated_at: datetime


class CampaignBase(ORMModel):
    name: str = Field(min_length=1, max_length=160)
    objective: str = Field(min_length=1, max_length=80)
    platform: str = Field(min_length=1, max_length=80)
    status: Literal["draft", "scheduled", "active", "paused", "completed"] = "draft"
    budget: float = Field(default=0, ge=0)
    content: str | None = Field(default=None, max_length=10000)
    approved: bool = False
    is_demo: bool = False


class CampaignCreate(CampaignBase):
    pass


class CampaignUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    objective: str | None = Field(default=None, min_length=1, max_length=80)
    platform: str | None = Field(default=None, min_length=1, max_length=80)
    status: Literal["draft", "scheduled", "active", "paused", "completed"] | None = None
    budget: float | None = Field(default=None, ge=0)
    content: str | None = Field(default=None, max_length=10000)
    approved: bool | None = None
    is_demo: bool | None = None


class Campaign(CampaignBase):
    id: int
    created_at: datetime
    updated_at: datetime
    generation_metadata: dict[str, Any] | None = None

    @field_validator("generation_metadata", mode="before")
    @classmethod
    def decode_generation_metadata(cls, value: Any) -> dict[str, Any] | None:
        if value is None:
            return None
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, dict):
            raise ValueError("Campaign generation metadata must be a JSON object")
        return value

    @computed_field
    @property
    def performance_metrics(self) -> dict[str, int] | None:
        metrics = (self.generation_metadata or {}).get("performance_metrics")
        if (
            isinstance(metrics, dict)
            and set(metrics) == {"reach", "clicks", "conversions"}
            and all(type(value) is int and value >= 0 for value in metrics.values())
        ):
            return metrics
        return None


SocialPostStatus = Literal["draft", "planned"]


class SocialPostCreate(ORMModel):
    platform: str = Field(min_length=1, max_length=80)
    caption: str = Field(min_length=1)
    planned_at: datetime | None = None
    status: SocialPostStatus = "draft"

    @field_validator("platform", "caption")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field must not be blank")
        return cleaned

    @field_validator("planned_at")
    @classmethod
    def normalize_planned_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class SocialPostUpdate(ORMModel):
    platform: str | None = Field(default=None, min_length=1, max_length=80)
    caption: str | None = Field(default=None, min_length=1)
    planned_at: datetime | None = None
    status: SocialPostStatus | None = None

    @field_validator("platform", "caption")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("This field must not be null")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field must not be blank")
        return cleaned

    @field_validator("status", mode="before")
    @classmethod
    def require_status_when_provided(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Status must not be null")
        return value

    @field_validator("planned_at")
    @classmethod
    def normalize_planned_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class SocialPostResponse(ORMModel):
    id: int
    platform: str
    caption: str
    planned_at: datetime | None
    status: SocialPostStatus
    created_at: datetime
    updated_at: datetime

    @field_validator("planned_at", "created_at", "updated_at")
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class SocialPostImageResponse(ORMModel):
    id: int
    social_post_id: int
    mime_type: str
    file_size_bytes: int
    width: int | None
    height: int | None
    provider: str
    model: str
    is_selected: bool
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class FollowUpBase(ORMModel):
    lead_id: int | None = None
    customer_id: int | None = None
    due_at: datetime
    status: Literal["pending", "completed", "overdue", "cancelled"] = "pending"
    priority: Literal["low", "medium", "normal", "high", "urgent"] = "normal"
    channel: Literal["email", "whatsapp", "phone", "in_person"] = "email"
    message: str | None = Field(default=None, max_length=5000)
    is_demo: bool = False

    @field_validator("due_at")
    @classmethod
    def normalize_due_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class FollowUpCreate(FollowUpBase):
    pass


class FollowUpUpdate(ORMModel):
    lead_id: int | None = None
    customer_id: int | None = None
    due_at: datetime | None = None
    status: Literal["pending", "completed", "overdue", "cancelled"] | None = None
    priority: Literal["low", "medium", "normal", "high", "urgent"] | None = None
    channel: Literal["email", "whatsapp", "phone", "in_person"] | None = None
    message: str | None = Field(default=None, max_length=5000)
    is_demo: bool | None = None

    @field_validator("due_at")
    @classmethod
    def normalize_due_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class FollowUp(FollowUpBase):
    id: int
    ai_generated: bool = False
    created_at: datetime
    updated_at: datetime


class ConversationBase(ORMModel):
    title: str = Field(min_length=1, max_length=160)
    role: Literal["user", "assistant", "system"] = "user"
    content: str = Field(min_length=1, max_length=MAX_CONVERSATION_CONTENT_LENGTH)
    is_demo: bool = False


class ConversationCreate(ConversationBase):
    pass


class ConversationUpdate(ORMModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    role: Literal["user", "assistant", "system"] | None = None
    content: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_CONVERSATION_CONTENT_LENGTH,
    )
    is_demo: bool | None = None


class Conversation(ConversationBase):
    id: int
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class BusinessSettingBase(ORMModel):
    key: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=10000)
    is_demo: bool = False


class BusinessSettingCreate(BusinessSettingBase):
    pass


class BusinessSettingUpdate(ORMModel):
    key: str | None = Field(default=None, min_length=1, max_length=120)
    value: str | None = Field(default=None, min_length=1, max_length=10000)
    is_demo: bool | None = None


class BusinessSetting(BusinessSettingBase):
    id: int
    created_at: datetime
    updated_at: datetime
