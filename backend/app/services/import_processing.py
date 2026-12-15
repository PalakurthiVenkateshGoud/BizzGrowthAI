from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from email_validator import EmailNotValidError, validate_email
from typing import Iterable, Literal

from sqlalchemy.orm import Session

from app.models import Customer, Lead, Product

ImportCategory = Literal["leads", "customers", "products"]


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
}

REQUIRED_FIELDS: dict[ImportCategory, tuple[str, ...]] = {
    "leads": ("name", "email", "source"),
    "customers": ("name", "email"),
    "products": ("name", "category", "price"),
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
    scores: dict[ImportCategory, int] = {"leads": 0, "customers": 0, "products": 0}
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
        clean = _clean_header(original)
        for field, aliases in FIELD_ALIASES[category].items():
            if clean in {_clean_header(alias) for alias in aliases}:
                if field not in mapped:
                    mapped[field] = original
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
    if errors:
        return None, tuple(errors)
    return {
        "name": name,
        "email": email,
        "source": source,
        "phone": phone,
        "status": status,
        "engagement_score": engagement_score,
        "is_demo": False,
    }, ()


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


def validate_and_normalize_rows(
    *,
    db: Session,
    category: ImportCategory,
    headers: Iterable[object],
    rows: Iterable[tuple[int, dict[str, object]]],
) -> ImportPreviewReport:
    mapped, unmapped, missing = detect_and_map_columns(headers, category=category)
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
        else:
            normalized, errors = _normalize_product(raw, mapped)

        duplicate_kind: str | None = None
        duplicate_target_id: int | None = None
        if normalized is not None:
            identity = str(normalized.get("email") or "").lower()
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
            else:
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
                if normalized_field is not None:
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
