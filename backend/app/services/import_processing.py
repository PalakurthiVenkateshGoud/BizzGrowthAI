from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from decimal import Decimal, InvalidOperation
from email_validator import EmailNotValidError, validate_email
from typing import Iterable, Literal

from sqlalchemy.orm import Session

from app.models import Campaign, Customer, FollowUp, Lead, Product, Transaction

ImportCategory = Literal[
    "leads",
    "customers",
    "products",
    "transactions",
    "campaigns",
    "follow_ups",
    "business_dataset",
]


@dataclass(frozen=True)
class ImportRowResult:
    source_row_number: int
    category: ImportCategory
    raw: dict[str, object]
    normalized: dict[str, object] | None
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    transformations: tuple[str, ...] = ()
    duplicate_kind: str | None = None
    duplicate_target_id: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "source_row_number": self.source_row_number,
            "category": self.category,
            "raw": self.raw,
            "normalized": self.normalized,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "transformations": list(self.transformations),
            "duplicate_kind": self.duplicate_kind,
            "duplicate_target_id": self.duplicate_target_id,
        }


@dataclass(frozen=True)
class ImportPreviewReport:
    category: ImportCategory
    mapped_columns: dict[str, str]
    unmapped_columns: tuple[str, ...]
    missing_required_columns: tuple[str, ...]
    row_results: tuple[ImportRowResult, ...]

    @property
    def valid_row_count(self) -> int:
        return sum(result.normalized is not None for result in self.row_results)

    @property
    def invalid_row_count(self) -> int:
        return sum(result.normalized is None for result in self.row_results)

    @property
    def duplicate_row_count(self) -> int:
        return sum(result.duplicate_kind is not None for result in self.row_results)

    def to_dict(self) -> dict[str, object]:
        return {
            "category": self.category,
            "mapped_columns": self.mapped_columns,
            "unmapped_columns": list(self.unmapped_columns),
            "missing_required_columns": list(self.missing_required_columns),
            "valid_row_count": self.valid_row_count,
            "invalid_row_count": self.invalid_row_count,
            "duplicate_row_count": self.duplicate_row_count,
            "row_results": [result.to_dict() for result in self.row_results],
        }


FIELD_ALIASES: dict[ImportCategory, dict[str, tuple[str, ...]]] = {
    "leads": {
        "name": ("name", "full_name", "lead_name", "customer_name"),
        "email": ("email", "email_address", "lead_email"),
        "source": ("source", "lead_source", "origin"),
        "phone": ("phone", "phone_number", "mobile"),
        "status": ("status", "lead_status"),
        "engagement_score": ("engagement_score", "engagement", "score"),
        "created_at": ("created_at", "lead_date", "date_created", "created_date"),
    },
    "customers": {
        "name": ("name", "full_name", "customer_name"),
        "email": ("email", "email_address", "customer_email"),
        "phone": ("phone", "phone_number", "mobile"),
        "segment": ("segment", "customer_segment"),
        "lifetime_value": ("lifetime_value", "customer_value", "ltv"),
        "sentiment": ("sentiment", "customer_sentiment"),
    },
    "products": {
        "name": ("name", "product_name", "item_name"),
        "category": ("category", "product_category"),
        "description": ("description", "product_description", "details"),
        "price": ("price", "unit_price", "product_price"),
        "in_stock": ("in_stock", "stock", "availability"),
    },
    "transactions": {
        "reference": ("reference", "transaction_id", "order_id", "payment_id"),
        "customer_email": ("customer_email", "email", "email_address"),
        "amount": ("amount", "transaction_amount", "total"),
        "currency": ("currency",),
        "status": ("status", "transaction_status", "payment_status"),
        "occurred_at": ("transaction_date", "occurred_at", "date", "created_at"),
        "description": ("description", "details"),
    },
    "campaigns": {
        "name": ("name", "campaign_name"),
        "objective": ("objective", "marketing_objective"),
        "platform": ("platform", "channel"),
        "status": ("status", "campaign_status"),
        "budget": ("budget", "planned_budget"),
        "content": ("content", "campaign_content", "description"),
        "target_audience": ("target_audience", "audience_description"),
        "audience_customer_emails": ("audience_customer_emails", "customer_emails"),
        "audience_lead_emails": ("audience_lead_emails", "lead_emails"),
        "approved": ("approved",),
        "reach": ("reach",),
        "clicks": ("clicks",),
        "conversions": ("conversions",),
    },
    "follow_ups": {
        "lead_email": ("lead_email",),
        "customer_email": ("customer_email",),
        "due_at": ("due_at", "follow_up_date", "reminder_date"),
        "status": ("status", "follow_up_status"),
        "channel": ("channel", "follow_up_channel"),
        "message": ("message", "notes", "follow_up_message"),
        "priority": ("priority", "follow_up_priority"),
    },
    "business_dataset": {
        "record_type": ("record_type",),
    },
}

REQUIRED_FIELDS: dict[ImportCategory, tuple[str, ...]] = {
    "leads": ("name", "email", "source"),
    "customers": ("name", "email"),
    "products": ("name", "category", "price"),
    "transactions": ("reference", "customer_email", "amount", "status", "occurred_at"),
    "campaigns": ("name", "objective", "platform"),
    "follow_ups": ("due_at",),
    "business_dataset": ("record_type",),
}


def _clean_header(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.strip().lower().replace("-", "_").replace("/", "_").split())


def detect_category(
    headers: Iterable[object],
    *,
    requested_category: ImportCategory | None = None,
) -> ImportCategory:
    if requested_category is not None:
        return requested_category
    normalized = {_clean_header(header) for header in headers if header is not None}
    scores: dict[ImportCategory, int] = {
        category: 0
        for category in FIELD_ALIASES
    }
    for category, field_aliases in FIELD_ALIASES.items():
        for aliases in field_aliases.values():
            scores[category] += len(normalized.intersection(
                {_clean_header(alias) for alias in aliases}
            ))
    if max(scores.values()) == 0:
        raise ValueError("Could not detect an approved import category.")
    best = max(scores, key=scores.get)
    if sum(score == scores[best] for score in scores.values()) > 1:
        raise ValueError("Could not uniquely detect an approved import category.")
    return best


def detect_and_map_columns(
    headers: Iterable[object],
    *,
    category: ImportCategory,
) -> tuple[dict[str, str], tuple[str, ...], tuple[str, ...]]:
    mapped: dict[str, str] = {}
    header_names: list[str] = []
    for original in headers:
        if not isinstance(original, str):
            continue
        header_names.append(original)
    for field, aliases in FIELD_ALIASES[category].items():
        for alias in aliases:
            match = next(
                (header for header in header_names if _clean_header(header) == _clean_header(alias)),
                None,
            )
            if match is not None:
                mapped[field] = match
                break

    unmapped = tuple(
        header
        for header in header_names
        if header not in mapped.values()
    )
    missing = tuple(
        field
        for field in REQUIRED_FIELDS[category]
        if field not in mapped
    )
    return mapped, unmapped, missing


def _text(value: object, field: str, limit: int) -> tuple[str | None, str | None]:
    if value is None:
        return None, f"{field} is required."
    if not isinstance(value, (str, int, float)):
        return None, f"{field} must be text."
    clean = str(value).strip()
    if not clean:
        return None, f"{field} is required."
    if len(clean) > limit:
        return None, f"{field} exceeds {limit} characters."
    return clean, None


def _email(value: object) -> tuple[str | None, str | None]:
    clean, error = _text(value, "email", 255)
    if error:
        return None, error
    try:
        return validate_email(clean, check_deliverability=False).normalized, None
    except EmailNotValidError:
        return None, "email is invalid."


def _integer(value: object, field: str, minimum: int, maximum: int) -> tuple[int | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, f"{field} is required."
    try:
        integer = int(str(value).strip())
    except (TypeError, ValueError):
        return None, f"{field} must be an integer."
    if integer < minimum or integer > maximum:
        return None, f"{field} must be between {minimum} and {maximum}."
    return integer, None


def _optional_integer(value: object, field: str, minimum: int, maximum: int) -> tuple[int | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, None
    return _integer(value, field, minimum, maximum)


def _decimal(value: object) -> tuple[Decimal | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, "price is required."
    try:
        decimal = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None, "price must be a number."
    if not decimal.is_finite() or decimal <= 0:
        return None, "price must be greater than zero."
    return decimal, None


def _optional_decimal(value: object) -> tuple[Decimal | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, None
    try:
        decimal = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None, "lifetime_value must be a number."
    if not decimal.is_finite() or decimal < 0:
        return None, "lifetime_value must be greater than or equal to zero."
    return decimal, None


def _boolean(value: object) -> tuple[bool | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, None
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True, None
    if normalized in {"false", "0", "no", "n"}:
        return False, None
    return None, "in_stock must be true/false, yes/no, or 1/0."


def _date_time(value: object, field: str) -> tuple[str | None, str | None]:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
    elif isinstance(value, (int, float)) or (
        isinstance(value, str) and re.fullmatch(r"\d{5}(?:\.\d+)?", value.strip())
    ):
        try:
            parsed = datetime(1899, 12, 30) + timedelta(days=float(value))
        except (OverflowError, ValueError):
            return None, f"{field} must be an ISO date or date-time."
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None, f"{field} must be an ISO date or date-time."
    else:
        return None, f"{field} is required."

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.isoformat(timespec="seconds"), None


def _record_id_for_email(
    db: Session,
    model: type[Lead] | type[Customer],
    email: str,
    dataset_version_id: int | None,
) -> int | None:
    if dataset_version_id is None:
        return None
    query = db.query(model).filter(
        model.dataset_version_id == dataset_version_id,
        model.is_demo.is_(False),
        model.email.ilike(email),
    )
    if model is Lead:
        query = query.filter(Lead.is_training_sample.is_(False))
    record = query.order_by(model.id.asc()).first()
    return record.id if record is not None else None


def _email_id_list(
    *,
    db: Session,
    value: object,
    field: str,
    model: type[Lead] | type[Customer],
    dataset_version_id: int | None,
) -> tuple[list[int], list[str]]:
    if value is None or not str(value).strip():
        return [], []
    ids: list[int] = []
    errors: list[str] = []
    seen: set[str] = set()
    for raw_email in str(value).split(";"):
        email, error = _email(raw_email)
        if error or email is None:
            errors.append(f"{field} contains an invalid email.")
            continue
        email_key = email.lower()
        if email_key in seen:
            continue
        seen.add(email_key)
        record_id = _record_id_for_email(db, model, email, dataset_version_id)
        if record_id is None:
            errors.append(f"{field} references a record outside the active dataset.")
            continue
        ids.append(record_id)
    return ids, errors


def _row_value(raw: dict[str, object], mapped_field: str, mapped_columns: dict[str, str]) -> object:
    column = mapped_columns.get(mapped_field)
    return raw.get(column) if column is not None else None


def _normalize_lead(raw: dict[str, object], mapped: dict[str, str]) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    errors: list[str] = []
    name, error = _text(_row_value(raw, "name", mapped), "name", 120)
    if error:
        errors.append(error)
    email, error = _email(_row_value(raw, "email", mapped))
    if error:
        errors.append(error)
    source, error = _text(_row_value(raw, "source", mapped), "source", 80)
    if error:
        errors.append(error)
    phone_value = _row_value(raw, "phone", mapped)
    phone, error = _text(phone_value, "phone", 30) if phone_value is not None and str(phone_value).strip() else (None, None)
    if error:
        errors.append(error)
    status_value = _row_value(raw, "status", mapped)
    status = "new"
    if status_value is not None and str(status_value).strip():
        status = str(status_value).strip().lower().replace(" ", "_")
        if status not in {"new", "contacted", "interested", "converted", "lost"}:
            errors.append("status must be new, contacted, interested, converted, or lost.")
    engagement_score = 50
    if "engagement_score" in mapped:
        engagement_score, error = _optional_integer(
            _row_value(raw, "engagement_score", mapped),
            "engagement_score",
            0,
            100,
        )
        if error:
            errors.append(error)
        if engagement_score is None:
            engagement_score = 50
    created_at = None
    if "created_at" in mapped:
        raw_created_at = _row_value(raw, "created_at", mapped)
        if raw_created_at is not None and str(raw_created_at).strip():
            created_at, error = _date_time(raw_created_at, "created_at")
            if error:
                errors.append(error)
    if errors:
        return None, tuple(errors)
    normalized = {
        "name": name,
        "email": email,
        "source": source,
        "phone": phone,
        "status": status,
        "engagement_score": engagement_score,
        "is_demo": False,
    }
    if created_at is not None:
        normalized["created_at"] = created_at
    return normalized, ()


def _normalize_customer(raw: dict[str, object], mapped: dict[str, str]) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    errors: list[str] = []
    name, error = _text(_row_value(raw, "name", mapped), "name", 120)
    if error:
        errors.append(error)
    email, error = _email(_row_value(raw, "email", mapped))
    if error:
        errors.append(error)
    phone_value = _row_value(raw, "phone", mapped)
    phone, error = _text(phone_value, "phone", 30) if phone_value is not None and str(phone_value).strip() else (None, None)
    if error:
        errors.append(error)
    segment_value = _row_value(raw, "segment", mapped)
    segment, error = _text(segment_value, "segment", 80) if segment_value is not None and str(segment_value).strip() else ("New", None)
    if error:
        errors.append(error)
    lifetime_value, error = _optional_decimal(_row_value(raw, "lifetime_value", mapped))
    if error:
        errors.append(error)
    if lifetime_value is None:
        lifetime_value = 0
    sentiment = "Neutral"
    sentiment_value = _row_value(raw, "sentiment", mapped)
    if sentiment_value is not None and str(sentiment_value).strip():
        sentiment = str(sentiment_value).strip().title()
        if sentiment not in {"Positive", "Neutral", "Negative"}:
            errors.append("sentiment must be Positive, Neutral, or Negative.")
    if errors:
        return None, tuple(errors)
    return {
        "name": name,
        "email": email,
        "phone": phone,
        "segment": segment,
        "lifetime_value": float(lifetime_value),
        "sentiment": sentiment,
        "is_demo": False,
    }, ()


def _normalize_product(raw: dict[str, object], mapped: dict[str, str]) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    errors: list[str] = []
    name, error = _text(_row_value(raw, "name", mapped), "name", 160)
    if error:
        errors.append(error)
    category, error = _text(_row_value(raw, "category", mapped), "category", 80)
    if error:
        errors.append(error)
    price, error = _decimal(_row_value(raw, "price", mapped))
    if error:
        errors.append(error)
    description_value = _row_value(raw, "description", mapped)
    description, error = _text(description_value, "description", 5000) if description_value is not None and str(description_value).strip() else (None, None)
    if error:
        errors.append(error)
    in_stock = True
    if "in_stock" in mapped:
        in_stock, error = _boolean(_row_value(raw, "in_stock", mapped))
        if error:
            errors.append(error)
        if in_stock is None:
            in_stock = True
    if errors:
        return None, tuple(errors)
    return {
        "name": name,
        "category": category,
        "description": description,
        "price": float(price) if price is not None else None,
        "in_stock": in_stock,
        "is_demo": False,
    }, ()


def _normalize_transaction(
    *,
    db: Session,
    raw: dict[str, object],
    mapped: dict[str, str],
    dataset_version_id: int | None,
    known_customer_emails: set[str] | None = None,
) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    errors: list[str] = []
    reference, error = _text(_row_value(raw, "reference", mapped), "reference", 100)
    if error:
        errors.append(error)
    customer_email, error = _email(_row_value(raw, "customer_email", mapped))
    if error:
        errors.append(error)
    customer_id = (
        _record_id_for_email(db, Customer, customer_email, dataset_version_id)
        if customer_email is not None
        else None
    )
    if (
        customer_email is not None
        and customer_id is None
        and customer_email.casefold() not in (known_customer_emails or set())
    ):
        errors.append("customer_email must reference a customer in the active dataset.")

    raw_amount = _row_value(raw, "amount", mapped)
    try:
        amount = Decimal(str(raw_amount).strip())
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")
        errors.append("amount must be a number.")
    if not amount.is_finite() or amount <= 0:
        if not any(error == "amount must be a number." for error in errors):
            errors.append("amount must be greater than zero.")

    status_value = _row_value(raw, "status", mapped)
    transaction_status = str(status_value or "").strip().lower()
    if transaction_status not in {"completed", "pending", "refunded", "cancelled"}:
        errors.append("status must be completed, pending, refunded, or cancelled.")

    occurred_at, error = _date_time(
        _row_value(raw, "occurred_at", mapped),
        "transaction_date",
    )
    if error:
        errors.append(error)

    currency_value = _row_value(raw, "currency", mapped)
    currency = str(currency_value or "USD").strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        errors.append("currency must be a three-letter code.")

    description_value = _row_value(raw, "description", mapped)
    description, error = (
        _text(description_value, "description", 255)
        if description_value is not None and str(description_value).strip()
        else (None, None)
    )
    if error:
        errors.append(error)

    if errors:
        return None, tuple(errors)
    normalized = {
        "reference": reference,
        "customer_id": customer_id,
        "amount": str(amount.quantize(Decimal("0.01"))),
        "currency": currency,
        "status": transaction_status,
        "occurred_at": occurred_at,
        "description": description,
        "is_demo": False,
    }
    if dataset_version_id is None:
        normalized["customer_email"] = customer_email
    return normalized, ()


def _normalize_campaign(
    *,
    db: Session,
    raw: dict[str, object],
    mapped: dict[str, str],
    dataset_version_id: int | None,
) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    errors: list[str] = []
    name, error = _text(_row_value(raw, "name", mapped), "name", 160)
    if error:
        errors.append(error)
    objective, error = _text(_row_value(raw, "objective", mapped), "objective", 80)
    if error:
        errors.append(error)
    platform, error = _text(_row_value(raw, "platform", mapped), "platform", 80)
    if error:
        errors.append(error)

    status_value = _row_value(raw, "status", mapped)
    campaign_status = str(status_value or "draft").strip().lower()
    if campaign_status not in {"draft", "scheduled", "active", "paused", "completed"}:
        errors.append("status must be draft, scheduled, active, paused, or completed.")

    budget_value, error = _optional_decimal(_row_value(raw, "budget", mapped))
    if error:
        errors.append(error)
    budget = budget_value if budget_value is not None else Decimal("0")

    content_value = _row_value(raw, "content", mapped)
    content, error = (
        _text(content_value, "content", 10000)
        if content_value is not None and str(content_value).strip()
        else (None, None)
    )
    if error:
        errors.append(error)
    target_audience_value = _row_value(raw, "target_audience", mapped)
    target_audience, error = (
        _text(target_audience_value, "target_audience", 300)
        if target_audience_value is not None and str(target_audience_value).strip()
        else (None, None)
    )
    if error:
        errors.append(error)

    customer_ids, customer_errors = _email_id_list(
        db=db,
        value=_row_value(raw, "audience_customer_emails", mapped),
        field="audience_customer_emails",
        model=Customer,
        dataset_version_id=dataset_version_id,
    )
    lead_ids, lead_errors = _email_id_list(
        db=db,
        value=_row_value(raw, "audience_lead_emails", mapped),
        field="audience_lead_emails",
        model=Lead,
        dataset_version_id=dataset_version_id,
    )
    errors.extend(customer_errors)
    errors.extend(lead_errors)
    if not customer_ids and not lead_ids:
        errors.append("At least one active-dataset lead or customer audience is required.")

    approved, error = _boolean(_row_value(raw, "approved", mapped))
    if error:
        errors.append(error)
    if approved is None:
        approved = False

    if errors:
        return None, tuple(errors)
    return {
        "name": name,
        "objective": objective,
        "platform": platform,
        "status": campaign_status,
        "budget": float(budget),
        "content": content,
        "target_audience": target_audience or "Selected active-dataset audience",
        "audience_customer_ids": customer_ids,
        "audience_lead_ids": lead_ids,
        "approved": approved,
        "is_demo": False,
    }, ()


def _normalize_follow_up(
    *,
    db: Session,
    raw: dict[str, object],
    mapped: dict[str, str],
    dataset_version_id: int | None,
) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    errors: list[str] = []
    lead_email_value = _row_value(raw, "lead_email", mapped)
    customer_email_value = _row_value(raw, "customer_email", mapped)
    lead_email = None
    customer_email = None
    lead_id = None
    customer_id = None

    if lead_email_value is not None and str(lead_email_value).strip():
        lead_email, error = _email(lead_email_value)
        if error:
            errors.append(error)
        elif lead_email is not None:
            lead_id = _record_id_for_email(db, Lead, lead_email, dataset_version_id)
            if lead_id is None:
                errors.append("lead_email must reference a lead in the active dataset.")

    if customer_email_value is not None and str(customer_email_value).strip():
        customer_email, error = _email(customer_email_value)
        if error:
            errors.append(error)
        elif customer_email is not None:
            customer_id = _record_id_for_email(db, Customer, customer_email, dataset_version_id)
            if customer_id is None:
                errors.append("customer_email must reference a customer in the active dataset.")

    if (lead_id is None) == (customer_id is None):
        errors.append("Provide exactly one valid lead_email or customer_email.")

    due_at, error = _date_time(_row_value(raw, "due_at", mapped), "due_at")
    if error:
        errors.append(error)

    status_value = _row_value(raw, "status", mapped)
    follow_up_status = str(status_value or "pending").strip().lower()
    if follow_up_status not in {"pending", "completed", "overdue", "cancelled"}:
        errors.append("status must be pending, completed, overdue, or cancelled.")

    channel_value = _row_value(raw, "channel", mapped)
    channel = str(channel_value or "phone").strip().lower().replace(" ", "_")
    if channel not in {"email", "whatsapp", "phone", "in_person"}:
        errors.append("channel must be email, whatsapp, phone, or in_person.")
    priority = str(_row_value(raw, "priority", mapped) or "normal").strip().lower()
    if priority not in {"low", "medium", "normal", "high", "urgent"}:
        errors.append("priority must be low, medium, high, normal, or urgent.")

    message_value = _row_value(raw, "message", mapped)
    message, error = (
        _text(message_value, "message", 4000)
        if message_value is not None and str(message_value).strip()
        else (None, None)
    )
    if error:
        errors.append(error)

    if errors:
        return None, tuple(errors)
    return {
        "lead_id": lead_id,
        "customer_id": customer_id,
        "due_at": due_at,
        "status": follow_up_status,
        "channel": channel,
        "message": message,
        "priority": priority,
        "ai_generated": False,
        "is_demo": False,
    }, ()


_BUSINESS_DATASET_TYPES = {
    "lead": "leads",
    "leads": "leads",
    "customer": "customers",
    "customers": "customers",
    "product": "products",
    "products": "products",
    "transaction": "transactions",
    "transactions": "transactions",
    "campaign": "campaigns",
    "campaigns": "campaigns",
    "follow_up": "follow_ups",
    "follow-up": "follow_ups",
    "followup": "follow_ups",
    "follow_ups": "follow_ups",
}


def _bundle_email_list(
    value: object,
    *,
    field: str,
    known_emails: set[str],
) -> tuple[list[str], list[str]]:
    if value is None or not str(value).strip():
        return [], []
    emails: list[str] = []
    errors: list[str] = []
    for raw_email in str(value).split(";"):
        email, error = _email(raw_email)
        if error or email is None:
            errors.append(f"{field} contains an invalid email.")
        elif email.casefold() not in known_emails:
            errors.append(f"{field} references a record missing from this dataset.")
        elif email.casefold() not in {item.casefold() for item in emails}:
            emails.append(email)
    return emails, errors


def _normalize_business_dataset_rows(
    *,
    db: Session,
    headers: list[str],
    rows: list[tuple[int, dict[str, object]]],
) -> ImportPreviewReport:
    mapped, unmapped, missing = detect_and_map_columns(
        headers,
        category="business_dataset",
    )
    lead_emails: set[str] = set()
    customer_emails: set[str] = set()
    row_categories: dict[int, str] = {}
    for row_number, raw in rows:
        record_type = str(raw.get(mapped.get("record_type", "record_type")) or "").strip().lower()
        row_category = _BUSINESS_DATASET_TYPES.get(record_type)
        if row_category is not None:
            row_categories[row_number] = row_category
            category_mapped, _, _ = detect_and_map_columns(
                headers,
                category=row_category,
            )
            email_value = _row_value(raw, "email", category_mapped) if row_category in {"leads", "customers"} else None
            email, error = _email(email_value)
            if error is None and email is not None:
                if row_category == "leads":
                    lead_emails.add(email.casefold())
                elif row_category == "customers":
                    customer_emails.add(email.casefold())

    results: list[ImportRowResult] = []
    seen: set[str] = set()
    for row_number, raw in rows:
        row_category = row_categories.get(row_number)
        normalized: dict[str, object] | None = None
        errors: tuple[str, ...] = ()
        if row_category is None:
            errors = ("record_type must be lead, customer, product, transaction, campaign, or follow_up.",)
        else:
            category_mapped, _, category_missing = detect_and_map_columns(
                headers,
                category=row_category,
            )
            if category_missing:
                errors = (
                    "Missing required columns for "
                    f"{row_category}: {', '.join(category_missing)}.",
                )
            elif row_category == "leads":
                normalized, errors = _normalize_lead(raw, category_mapped)
            elif row_category == "customers":
                normalized, errors = _normalize_customer(raw, category_mapped)
                if normalized is not None:
                    existing = db.query(Customer.id).filter(
                        Customer.is_demo.is_(False),
                        Customer.email.ilike(str(normalized["email"])),
                    ).first()
                    if existing is not None:
                        errors = ("Customer email already exists in this account.",)
                        normalized = None
            elif row_category == "products":
                normalized, errors = _normalize_product(raw, category_mapped)
            elif row_category == "transactions":
                normalized, errors = _normalize_transaction(
                    db=db,
                    raw=raw,
                    mapped=category_mapped,
                    dataset_version_id=None,
                    known_customer_emails=customer_emails,
                )
            elif row_category == "campaigns":
                campaign_name, error_name = _text(raw.get("campaign_name") or raw.get("name"), "campaign_name", 160)
                objective, error_objective = _text(raw.get("objective"), "objective", 80)
                platform, error_platform = _text(raw.get("platform"), "platform", 80)
                campaign_status = str(raw.get("campaign_status") or raw.get("status") or "draft").strip().lower()
                errors_list = [error for error in (error_name, error_objective, error_platform) if error]
                if campaign_status not in {"draft", "scheduled", "active", "paused", "completed"}:
                    errors_list.append("campaign_status must be draft, scheduled, active, paused, or completed.")
                budget, budget_error = _optional_decimal(raw.get("budget"))
                if budget_error:
                    errors_list.append(budget_error.replace("lifetime_value", "budget"))
                audience_customers, customer_errors = _bundle_email_list(
                    raw.get("audience_customer_emails"),
                    field="audience_customer_emails",
                    known_emails=customer_emails,
                )
                audience_leads, lead_errors = _bundle_email_list(
                    raw.get("audience_lead_emails"),
                    field="audience_lead_emails",
                    known_emails=lead_emails,
                )
                errors_list.extend(customer_errors)
                errors_list.extend(lead_errors)
                if not audience_customers and not audience_leads:
                    errors_list.append("Campaign needs at least one linked audience record.")
                approved, approved_error = _boolean(raw.get("approved"))
                if approved_error:
                    errors_list.append(approved_error.replace("in_stock", "approved"))
                performance: dict[str, int] = {}
                for metric in ("reach", "clicks", "conversions"):
                    raw_metric = _row_value(raw, metric, category_mapped)
                    if raw_metric is None or not str(raw_metric).strip():
                        continue
                    value, metric_error = _optional_integer(raw_metric, metric, 0, 2_147_483_647)
                    if metric_error:
                        errors_list.append(metric_error)
                    elif value is not None:
                        performance[metric] = value
                if not errors_list:
                    normalized = {
                        "name": campaign_name,
                        "objective": objective,
                        "platform": platform,
                        "status": campaign_status,
                        "budget": float(budget or 0),
                        "content": raw.get("content") or None,
                        "approved": approved is True,
                        "is_demo": False,
                        "audience_customer_emails": audience_customers,
                        "audience_lead_emails": audience_leads,
                        **({"performance_metrics": performance} if performance else {}),
                    }
                errors = tuple(errors_list)
            else:
                due_at, due_error = _date_time(raw.get("due_at"), "due_at")
                lead_email, lead_error = _email(raw.get("lead_email")) if raw.get("lead_email") else (None, None)
                customer_email, customer_error = _email(raw.get("customer_email")) if raw.get("customer_email") else (None, None)
                errors_list = [error for error in (due_error, lead_error, customer_error) if error]
                if bool(lead_email) == bool(customer_email):
                    errors_list.append("Follow-up needs exactly one lead_email or customer_email.")
                if lead_email and lead_email.casefold() not in lead_emails:
                    errors_list.append("lead_email references a lead missing from this dataset.")
                if customer_email and customer_email.casefold() not in customer_emails:
                    errors_list.append("customer_email references a customer missing from this dataset.")
                follow_up_status = str(raw.get("follow_up_status") or raw.get("status") or "pending").strip().lower()
                if follow_up_status not in {"pending", "completed", "overdue", "cancelled"}:
                    errors_list.append("follow_up_status must be pending, completed, overdue, or cancelled.")
                priority = str(raw.get("priority") or "normal").strip().lower()
                if priority not in {"low", "medium", "normal", "high", "urgent"}:
                    errors_list.append("priority must be low, medium, high, normal, or urgent.")
                channel = str(raw.get("channel") or "phone").strip().lower().replace(" ", "_")
                if channel not in {"email", "whatsapp", "phone", "in_person"}:
                    errors_list.append("channel must be email, whatsapp, phone, or in_person.")
                if not errors_list:
                    normalized = {
                        "lead_email": lead_email,
                        "customer_email": customer_email,
                        "due_at": due_at,
                        "status": follow_up_status,
                        "priority": priority,
                        "channel": channel,
                        "message": raw.get("message") or None,
                        "ai_generated": False,
                        "is_demo": False,
                    }
                errors = tuple(errors_list)

        identity = None
        duplicate_kind = None
        if normalized is not None and row_category is not None:
            if row_category in {"leads", "customers"}:
                identity = f"{row_category}:{str(normalized['email']).casefold()}"
                model = Lead if row_category == "leads" else Customer
                existing_query = db.query(model.id).filter(
                    model.is_demo.is_(False),
                    model.email.ilike(str(normalized["email"])),
                )
                if row_category == "leads":
                    existing_query = existing_query.filter(Lead.is_training_sample.is_(False))
                if existing_query.first() is not None:
                    duplicate_kind = "existing_record"
            elif row_category == "transactions":
                identity = f"transaction:{str(normalized['reference']).casefold()}"
            elif row_category == "campaigns":
                identity = f"campaign:{str(normalized['name']).casefold()}"
            elif row_category == "follow_ups":
                email_key = normalized["lead_email"] or normalized["customer_email"]
                identity = f"follow_up:{str(email_key).casefold()}:{normalized['due_at']}"
            if identity in seen:
                duplicate_kind = "duplicate_in_file"
            if identity:
                seen.add(identity)
        warnings = ("Duplicate candidate; no record was changed or created.",) if duplicate_kind else ()
        results.append(ImportRowResult(
            source_row_number=row_number,
            category=row_category or "business_dataset",
            raw=dict(raw),
            normalized=normalized,
            errors=errors,
            warnings=warnings,
            duplicate_kind=duplicate_kind,
        ))

    return ImportPreviewReport(
        category="business_dataset",
        mapped_columns=mapped,
        unmapped_columns=unmapped,
        missing_required_columns=missing,
        row_results=tuple(results),
    )


def validate_and_normalize_rows(
    *,
    db: Session,
    category: ImportCategory,
    headers: Iterable[object],
    rows: Iterable[tuple[int, dict[str, object]]],
    dataset_version_id: int | None = None,
    column_mapping: dict[str, str] | None = None,
) -> ImportPreviewReport:
    headers = list(headers)
    rows = list(rows)
    if category == "business_dataset":
        return _normalize_business_dataset_rows(
            db=db,
            headers=list(headers),
            rows=rows,
        )
    mapped, unmapped, missing = detect_and_map_columns(headers, category=category)
    if column_mapping is not None:
        known_headers = {header for header in headers if isinstance(header, str)}
        invalid = {
            (field, source)
            for field, source in column_mapping.items()
            if field not in FIELD_ALIASES[category]
            or (source and source not in known_headers)
        }
        if invalid:
            raise ValueError("Column mapping contains an unknown field or source column.")
        selected = {
            field: source
            for field, source in column_mapping.items()
            if source
        }
        if len(set(selected.values())) != len(selected):
            raise ValueError("A source column can only map to one target field.")
        mapped = selected
        unmapped = tuple(
            header
            for header in headers
            if isinstance(header, str) and header not in mapped.values()
        )
        missing = tuple(
            field for field in REQUIRED_FIELDS[category] if field not in mapped
        )
    results: list[ImportRowResult] = []
    seen: dict[str, int] = {}

    for source_row_number, raw in rows:
        normalized: dict[str, object] | None = None
        errors: tuple[str, ...]
        warnings: list[str] = []
        transformations: list[str] = []

        if category == "leads":
            normalized, errors = _normalize_lead(raw, mapped)
        elif category == "customers":
            normalized, errors = _normalize_customer(raw, mapped)
        elif category == "products":
            normalized, errors = _normalize_product(raw, mapped)
        elif category == "transactions":
            normalized, errors = _normalize_transaction(
                db=db,
                raw=raw,
                mapped=mapped,
                dataset_version_id=dataset_version_id,
            )
        elif category == "campaigns":
            normalized, errors = _normalize_campaign(
                db=db,
                raw=raw,
                mapped=mapped,
                dataset_version_id=dataset_version_id,
            )
        else:
            normalized, errors = _normalize_follow_up(
                db=db,
                raw=raw,
                mapped=mapped,
                dataset_version_id=dataset_version_id,
            )

        duplicate_kind: str | None = None
        duplicate_target_id: int | None = None
        if normalized is not None:
            identity = ""
            if category == "products":
                identity = f"{normalized['name'].lower()}|{normalized['category'].lower()}"
                existing = (
                    db.query(Product)
                    .filter(Product.is_demo.is_(False))
                    .filter(Product.name.ilike(str(normalized["name"])))
                    .filter(Product.category.ilike(str(normalized["category"])))
                    .first()
                )
                if existing is not None:
                    duplicate_kind = "existing_record"
                    duplicate_target_id = existing.id
            elif category in {"leads", "customers"}:
                identity = str(normalized.get("email") or "").lower()
                model = Lead if category == "leads" else Customer
                query = db.query(model).filter(
                    model.is_demo.is_(False),
                    model.email.ilike(identity),
                )
                if category == "leads":
                    query = query.filter(model.is_training_sample.is_(False))
                existing = query.first()
                if existing is not None:
                    duplicate_kind = "existing_record"
                    duplicate_target_id = existing.id
            elif category == "transactions":
                identity = str(normalized["reference"]).lower()
                existing = (
                    db.query(Transaction)
                    .filter(
                        Transaction.dataset_version_id == dataset_version_id,
                        Transaction.reference.ilike(str(normalized["reference"])),
                    )
                    .first()
                )
                if existing is not None:
                    duplicate_kind = "existing_record"
                    duplicate_target_id = existing.id
            elif category == "campaigns":
                identity = str(normalized["name"]).lower()
                existing = (
                    db.query(Campaign)
                    .filter(
                        Campaign.dataset_version_id == dataset_version_id,
                        Campaign.is_demo.is_(False),
                        Campaign.name.ilike(str(normalized["name"])),
                    )
                    .first()
                )
                if existing is not None:
                    duplicate_kind = "existing_record"
                    duplicate_target_id = existing.id
            else:
                target_key = (
                    f"lead:{normalized['lead_id']}"
                    if normalized["lead_id"] is not None
                    else f"customer:{normalized['customer_id']}"
                )
                identity = f"{target_key}|{normalized['due_at']}"
                due_at = datetime.fromisoformat(str(normalized["due_at"]))
                existing_query = db.query(FollowUp).filter(
                    FollowUp.dataset_version_id == dataset_version_id,
                    FollowUp.due_at == due_at,
                    FollowUp.is_demo.is_(False),
                )
                if normalized["lead_id"] is not None:
                    existing_query = existing_query.filter(
                        FollowUp.lead_id == normalized["lead_id"],
                    )
                else:
                    existing_query = existing_query.filter(
                        FollowUp.customer_id == normalized["customer_id"],
                    )
                existing = existing_query.first()
                if existing is not None:
                    duplicate_kind = "existing_record"
                    duplicate_target_id = existing.id

            if identity and identity in seen:
                duplicate_kind = "duplicate_in_file"
                duplicate_target_id = None
            elif identity:
                seen[identity] = source_row_number

            if duplicate_kind is not None:
                warnings.append("Duplicate candidate; no record was changed or created.")

        if normalized is not None:
            for field, original_value in raw.items():
                normalized_field = next(
                    (
                        target
                        for target, source_column in mapped.items()
                        if source_column == field
                    ),
                    None,
                )
                if normalized_field is not None and normalized_field in normalized:
                    transformed = normalized.get(normalized_field)
                    if original_value is not None and str(original_value).strip() != str(transformed).strip():
                        transformations.append(
                            f"{field}: trimmed/normalized to {normalized_field}"
                        )

        if missing:
            warnings.append(
                "Missing required source columns: " + ", ".join(missing) + "."
            )

        results.append(ImportRowResult(
            source_row_number=source_row_number,
            category=category,
            raw=dict(raw),
            normalized=normalized,
            errors=errors,
            warnings=tuple(warnings),
            transformations=tuple(transformations),
            duplicate_kind=duplicate_kind,
            duplicate_target_id=duplicate_target_id,
        ))

    return ImportPreviewReport(
        category=category,
        mapped_columns=mapped,
        unmapped_columns=unmapped,
        missing_required_columns=missing,
        row_results=tuple(results),
    )
