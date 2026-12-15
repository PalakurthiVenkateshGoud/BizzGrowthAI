from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, inspect
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import (
    Customer,
    DatasetVersion,
    Lead,
    Product,
    SourceRow,
)

router = APIRouter()

MAX_EDA_LIMIT = 500


def _source_rows_count(db: Session, version_id: int) -> int:
    return (
        db.query(SourceRow)
        .filter(
            SourceRow.dataset_version_id == version_id,
            SourceRow.status == "imported",
        )
        .count()
    )


def _resolve_ready_version(
    db: Session,
    dataset_id: int,
    version_id: int | None,
) -> DatasetVersion:
    dataset_version = None
    if version_id is not None:
        dataset_version = db.query(DatasetVersion).filter(
            DatasetVersion.id == version_id,
            DatasetVersion.dataset_id == dataset_id,
        ).one_or_none()
    else:
        dataset_version = db.query(DatasetVersion).filter(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.status == "ready",
            DatasetVersion.is_active.is_(True),
        ).order_by(DatasetVersion.version_number.desc()).first()
    if dataset_version is None:
        raise HTTPException(
            status_code=404,
            detail="No ready active dataset version found.",
        )
    return dataset_version


def _column_types(model) -> dict[str, str]:
    mapper = inspect(model)
    return {
        column.key: str(column.columns[0].type)
        for column in mapper.column_attrs
    }


@router.get("/datasets/{dataset_id}/eda")
def get_dataset_eda(
    dataset_id: int,
    version_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=MAX_EDA_LIMIT),
    db: Session = Depends(get_db),
) -> dict:
    version = _resolve_ready_version(db, dataset_id, version_id)
    if version.status != "ready":
        raise HTTPException(status_code=409, detail="Dataset version is not ready.")

    tables = []
    for name, model in (
        ("leads", Lead),
        ("customers", Customer),
        ("products", Product),
    ):
        records = (
            db.query(model)
            .filter(model.dataset_version_id == version.id)
            .filter(model.source_row_id.is_not(None))
            .limit(limit)
            .all()
        )
        total = (
            db.query(func.count(model.id))
            .filter(model.dataset_version_id == version.id)
            .filter(model.source_row_id.is_not(None))
            .scalar()
            or 0
        )
        missing: dict[str, int] = {}
        if records:
            first = records[0]
            for column in inspect(model).column_attrs:
                key = column.key
                missing[key] = sum(
                    getattr(record, key, None) is None
                    for record in records
                )
        distributions: dict[str, list[dict[str, object]]] = {}
        duplicate_counts: dict[str, int] = {}
        numeric_summaries: dict[str, dict[str, float]] = {}
        if name == "leads":
            for field in ("status", "source"):
                rows = (
                    db.query(getattr(Lead, field), func.count(Lead.id))
                    .filter(Lead.dataset_version_id == version.id)
                    .filter(Lead.source_row_id.is_not(None))
                    .group_by(getattr(Lead, field))
                    .order_by(func.count(Lead.id).desc())
                    .limit(limit)
                    .all()
                )
                distributions[field] = [
                    {"value": value, "count": int(count)}
                    for value, count in rows
                ]
            lead_count = int(
                db.query(func.count(Lead.id))
                .filter(
                    Lead.dataset_version_id == version.id,
                    Lead.source_row_id.is_not(None),
                )
                .scalar()
                or 0
            )
            unique_email_count = int(
                db.query(func.count(func.distinct(Lead.email)))
                .filter(
                    Lead.dataset_version_id == version.id,
                    Lead.source_row_id.is_not(None),
                )
                .scalar()
                or 0
            )
            duplicate_counts["email"] = max(0, lead_count - unique_email_count)
            scores = [lead.engagement_score for lead in records]
            if scores:
                numeric_summaries["engagement_score"] = {
                    "min": float(min(scores)),
                    "max": float(max(scores)),
                    "average": float(sum(scores) / len(scores)),
                }
        elif name == "customers":
            for field in ("segment", "sentiment"):
                rows = (
                    db.query(getattr(Customer, field), func.count(Customer.id))
                    .filter(Customer.dataset_version_id == version.id)
                    .filter(Customer.source_row_id.is_not(None))
                    .group_by(getattr(Customer, field))
                    .order_by(func.count(Customer.id).desc())
                    .limit(limit)
                    .all()
                )
                distributions[field] = [
                    {"value": value, "count": int(count)}
                    for value, count in rows
                ]
            customer_count = int(
                db.query(func.count(Customer.id))
                .filter(
                    Customer.dataset_version_id == version.id,
                    Customer.source_row_id.is_not(None),
                )
                .scalar()
                or 0
            )
            unique_email_count = int(
                db.query(func.count(func.distinct(Customer.email)))
                .filter(
                    Customer.dataset_version_id == version.id,
                    Customer.source_row_id.is_not(None),
                )
                .scalar()
                or 0
            )
            duplicate_counts["email"] = max(0, customer_count - unique_email_count)
            values = [customer.lifetime_value for customer in records]
            if values:
                numeric_summaries["lifetime_value"] = {
                    "min": float(min(values)),
                    "max": float(max(values)),
                    "average": float(sum(values) / len(values)),
                }
        else:
            rows = (
                db.query(Product.category, func.count(Product.id))
                .filter(Product.dataset_version_id == version.id)
                .filter(Product.source_row_id.is_not(None))
                .group_by(Product.category)
                .order_by(func.count(Product.id).desc())
                .limit(limit)
                .all()
            )
            distributions["category"] = [
                {"value": value, "count": int(count)}
                for value, count in rows
            ]
            prices = [product.price for product in records]
            if prices:
                numeric_summaries["price"] = {
                    "min": float(min(prices)),
                    "max": float(max(prices)),
                    "average": float(sum(prices) / len(prices)),
                }
        tables.append({
            "table": name,
            "row_count": int(total),
            "sample_count": len(records),
            "column_types": _column_types(model),
            "missing_values_in_sample": missing,
            "distributions": distributions,
            "duplicate_counts": duplicate_counts,
            "numeric_summaries": numeric_summaries,
        })

    return {
        "dataset_id": dataset_id,
        "dataset_version_id": version.id,
        "version_number": version.version_number,
        "status": "available" if _source_rows_count(db, version.id) else "insufficient_data",
        "source_row_count": _source_rows_count(db, version.id),
        "limit": limit,
        "tables": tables,
        "unavailable": [
            "correlation",
            "product-sales",
            "repeat-purchase",
            "retention",
            "churn",
            "revenue",
            "refund",
        ],
    }
