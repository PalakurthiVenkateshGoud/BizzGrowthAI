from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ImportSourceRowResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_row_number: int
    category: Literal[
        "leads",
        "customers",
        "products",
        "transactions",
        "campaigns",
        "follow_ups",
        "business_dataset",
    ]
    raw: dict[str, object]
    normalized: dict[str, object] | None
    errors: list[str]
    warnings: list[str]
    transformations: list[str]
    duplicate_kind: str | None
    duplicate_target_id: int | None


class ImportPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: int
    idempotency_key: str
    category: Literal[
        "leads",
        "customers",
        "products",
        "transactions",
        "campaigns",
        "follow_ups",
        "business_dataset",
    ]
    detected_category: Literal[
        "leads",
        "customers",
        "products",
        "transactions",
        "campaigns",
        "follow_ups",
        "business_dataset",
    ]
    original_name: str
    file_format: Literal["csv", "xlsx"]
    sheet_name: str | None
    mapped_columns: dict[str, str]
    unmapped_columns: list[str]
    missing_required_columns: list[str]
    valid_row_count: int
    invalid_row_count: int
    duplicate_row_count: int
    expected_effects: dict[str, int]
    rows: list[ImportSourceRowResponse]


class ImportConfirmResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: int
    dataset_id: int | None = None
    dataset_version_id: int | None = None
    status: Literal["completed", "failed"]
    imported_count: int
    rejected_count: int
    duplicate_count: int
    failed_count: int


class ImportMappingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapped_columns: dict[str, str] = Field(max_length=100)
