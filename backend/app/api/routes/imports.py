import hashlib
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import (
    BusinessDataset,
    Campaign,
    Customer,
    DatasetVersion,
    ImportBatch,
    FollowUp,
    Lead,
    Product,
    SourceRow,
    Transaction,
    UploadedFile,
)
from app.schemas.imports import (
    ImportConfirmResponse,
    ImportMappingRequest,
    ImportPreviewResponse,
    ImportSourceRowResponse,
)
from app.services.import_files import (
    ImportFileError,
    MAX_FILE_BYTES_EXACT,
    parse_csv,
    parse_xlsx,
    validate_upload_metadata,
)
from app.services.import_processing import (
    ImportCategory,
    detect_category,
    validate_and_normalize_rows,
)
from app.services.dataset_context import resolve_dataset_context
from app.services.ownership import AUTHENTICATED_USER_ID_KEY

router = APIRouter()

def _json_dict(value: str | None) -> dict:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _existing_preview(
    batch: ImportBatch,
    *,
    db: Session,
    idempotency_key: str,
) -> ImportPreviewResponse:
    uploaded_file = batch.files[0] if batch.files else None
    source_rows = (
        db.query(SourceRow)
        .filter(SourceRow.import_batch_id == batch.id)
        .order_by(SourceRow.source_row_number.asc())
        .all()
    )
    category = "leads"
    rows: list[ImportSourceRowResponse] = []
    for source_row in source_rows:
        raw = json.loads(source_row.raw_json)
        normalized = json.loads(source_row.normalized_json) if source_row.normalized_json else None
        if source_row.target_table in {
            "leads",
            "customers",
            "products",
            "transactions",
            "campaigns",
            "follow_ups",
            "business_dataset",
        }:
            category = source_row.target_table
        error_json = json.loads(source_row.error_json) if source_row.error_json else {}
        errors = error_json.get("errors", []) if isinstance(error_json, dict) else []
        warnings = error_json.get("warnings", []) if isinstance(error_json, dict) else []
        transformations = error_json.get("transformations", []) if isinstance(error_json, dict) else []
        rows.append(ImportSourceRowResponse(
            source_row_number=source_row.source_row_number,
            category=category,
            raw=raw,
            normalized=normalized,
            errors=errors,
            warnings=warnings,
            transformations=transformations,
            duplicate_kind=error_json.get("duplicate_kind") if isinstance(error_json, dict) else None,
            duplicate_target_id=source_row.target_record_id if source_row.target_table else None,
        ))

    summary = _json_dict(batch.summary_json)
    if summary.get("category") in {
        "leads",
        "customers",
        "products",
        "transactions",
        "campaigns",
        "follow_ups",
        "business_dataset",
    }:
        category = summary["category"]
    return ImportPreviewResponse(
        batch_id=batch.id,
        idempotency_key=idempotency_key,
        category=category,
        detected_category=category,
        original_name=uploaded_file.original_name if uploaded_file else "unknown",
        file_format=uploaded_file.file_format if uploaded_file else "csv",
        sheet_name=uploaded_file.sheet_name if uploaded_file else None,
        mapped_columns=summary.get("mapped_columns", {}),
        unmapped_columns=summary.get("unmapped_columns", []),
        missing_required_columns=summary.get("missing_required_columns", []),
        valid_row_count=summary.get("valid_row_count", 0),
        invalid_row_count=summary.get("invalid_row_count", 0),
        duplicate_row_count=summary.get("duplicate_row_count", 0),
        expected_effects=summary.get("expected_effects", {
            "create": summary.get("valid_row_count", 0),
            "reject": summary.get("invalid_row_count", 0),
            "duplicate": summary.get("duplicate_row_count", 0),
        }),
        rows=rows,
    )


def _owner_scoped_idempotency_key(user_id: int, key: str) -> str:
    if not isinstance(user_id, int):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return hashlib.sha256(f"{user_id}:{key}".encode("utf-8")).hexdigest()


@router.post("/imports/preview", response_model=ImportPreviewResponse)
async def preview_import(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
    category: ImportCategory | None = None,
    dataset_name: str = Query(default="Imported Dataset", min_length=1, max_length=160),
    append_to_active: bool = Query(default=False),
    idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
) -> ImportPreviewResponse:
    content_buffer = bytearray()
    async for chunk in request.stream():
        if len(content_buffer) + len(chunk) > MAX_FILE_BYTES_EXACT:
            raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit.")
        content_buffer.extend(chunk)
    content = bytes(content_buffer)
    content_type = request.headers.get("content-type")
    try:
        file_format = validate_upload_metadata(
            filename=filename,
            content_type=content_type,
            content=content,
        )
        if file_format == "csv":
            headers, rows = parse_csv(content)
            sheet_name = None
        else:
            sheet_name, headers, rows = parse_xlsx(content)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        detected = detect_category(headers, requested_category=category)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    digest = hashlib.sha256(content).hexdigest()
    client_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else (
        f"{digest}-{detected}"
    )
    if len(client_key) > 128:
        client_key = client_key[:128]
    user_id = db.info.get(AUTHENTICATED_USER_ID_KEY)
    if not isinstance(user_id, int):
        raise HTTPException(status_code=401, detail="Authentication required.")
    stable_key = _owner_scoped_idempotency_key(user_id, client_key)

    existing = db.query(ImportBatch).filter(
        ImportBatch.idempotency_key == stable_key
    ).first()
    if existing is None:
        existing = db.query(ImportBatch).filter(
            ImportBatch.idempotency_key == client_key
        ).first()
    if existing is not None:
        return _existing_preview(existing, db=db, idempotency_key=client_key)

    if detected == "business_dataset" and append_to_active:
        raise HTTPException(
            status_code=422,
            detail="A complete business dataset creates its own isolated dataset version.",
        )
    if detected in {"transactions", "campaigns", "follow_ups"} and not append_to_active:
        raise HTTPException(
            status_code=422,
            detail="This category must be added to the active dataset to preserve its record associations.",
        )

    active_version = resolve_dataset_context(db) if append_to_active else None
    if append_to_active and active_version is None:
        raise HTTPException(
            status_code=409,
            detail="There is no active ready dataset to append to.",
        )

    report = validate_and_normalize_rows(
        db=db,
        category=detected,
        headers=headers,
        rows=rows,
        dataset_version_id=active_version.id if active_version is not None else None,
    )
    expected_effects = {
        "create": report.valid_row_count - report.duplicate_row_count,
        "reject": report.invalid_row_count,
        "duplicate": report.duplicate_row_count,
    }

    if active_version is not None:
        dataset = active_version.dataset
        version = active_version
    else:
        dataset = BusinessDataset(
            name=dataset_name,
            description="Source-backed import dataset",
            is_active=False,
        )
        db.add(dataset)
        db.flush()
        version = DatasetVersion(
            dataset_id=dataset.id,
            version_number=1,
            status="draft",
            is_active=False,
        )
        db.add(version)
        db.flush()

    batch = ImportBatch(
        dataset_version_id=version.id,
        idempotency_key=stable_key,
        status="validated",
        summary_json=json.dumps({
            "mapped_columns": report.mapped_columns,
            "unmapped_columns": list(report.unmapped_columns),
            "missing_required_columns": list(report.missing_required_columns),
            "category": detected,
            "append_to_active": append_to_active,
            "valid_row_count": report.valid_row_count,
            "invalid_row_count": report.invalid_row_count,
            "duplicate_row_count": report.duplicate_row_count,
            "expected_effects": expected_effects,
        }),
    )
    db.add(batch)
    db.flush()
    uploaded = UploadedFile(
        import_batch_id=batch.id,
        original_name=filename.strip()[:255],
        storage_key=None,
        sha256=digest,
        mime_type=content_type.split(";", 1)[0].strip().lower() if content_type else (
            "text/csv" if file_format == "csv"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        file_format=file_format,
        file_size_bytes=len(content),
        sheet_name=sheet_name,
        status="validated",
    )
    db.add(uploaded)
    db.flush()

    for result in report.row_results:
        duplicate_kind = result.duplicate_kind
        source_row = SourceRow(
            dataset_version_id=version.id,
            import_batch_id=batch.id,
            uploaded_file_id=uploaded.id,
            source_row_number=result.source_row_number,
            sheet_name=sheet_name,
            raw_json=json.dumps(result.raw, ensure_ascii=False),
            normalized_json=json.dumps(result.normalized, ensure_ascii=False) if result.normalized else None,
            target_table=result.category if result.normalized else None,
            status="validated" if result.normalized and not duplicate_kind else ("rejected" if result.errors else "skipped"),
            error_json=json.dumps({
                "errors": list(result.errors),
                "warnings": list(result.warnings),
                "transformations": list(result.transformations),
                "duplicate_kind": duplicate_kind,
            }),
            target_record_id=result.duplicate_target_id,
        )
        db.add(source_row)

    try:
        db.commit()
        db.refresh(batch)
    except (IntegrityError, SQLAlchemyError):
        db.rollback()
        raise HTTPException(status_code=409, detail="Could not create the import preview.") from None

    return _existing_preview(batch, db=db, idempotency_key=client_key)


@router.patch("/imports/{batch_id}/mapping", response_model=ImportPreviewResponse)
def update_import_mapping(
    batch_id: int,
    payload: ImportMappingRequest,
    db: Session = Depends(get_db),
) -> ImportPreviewResponse:
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Import batch not found.")
    if batch.status != "validated":
        raise HTTPException(status_code=409, detail="Only a validated preview can be remapped.")
    summary = _json_dict(batch.summary_json)
    category = summary.get("category")
    if category == "business_dataset":
        raise HTTPException(
            status_code=422,
            detail="Complete dataset imports use record-type specific mappings.",
        )
    if category not in {
        "leads", "customers", "products", "transactions", "campaigns", "follow_ups",
    }:
        raise HTTPException(status_code=409, detail="Import category is unavailable.")

    source_rows = (
        db.query(SourceRow)
        .filter(SourceRow.import_batch_id == batch.id)
        .order_by(SourceRow.source_row_number.asc())
        .all()
    )
    raw_rows = [
        (record.source_row_number, json.loads(record.raw_json))
        for record in source_rows
    ]
    headers = list(raw_rows[0][1]) if raw_rows else []
    try:
        report = validate_and_normalize_rows(
            db=db,
            category=category,
            headers=headers,
            rows=raw_rows,
            dataset_version_id=batch.dataset_version_id,
            column_mapping=payload.mapped_columns,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    for record, result in zip(source_rows, report.row_results, strict=True):
        record.normalized_json = (
            json.dumps(result.normalized, ensure_ascii=False)
            if result.normalized else None
        )
        record.target_table = result.category if result.normalized else None
        record.target_record_id = result.duplicate_target_id
        record.status = (
            "validated" if result.normalized and not result.duplicate_kind
            else "rejected" if result.errors
            else "skipped"
        )
        record.error_json = json.dumps({
            "errors": list(result.errors),
            "warnings": list(result.warnings),
            "transformations": list(result.transformations),
            "duplicate_kind": result.duplicate_kind,
        })

    expected_effects = {
        "create": report.valid_row_count - report.duplicate_row_count,
        "reject": report.invalid_row_count,
        "duplicate": report.duplicate_row_count,
    }
    summary.update({
        "mapped_columns": report.mapped_columns,
        "unmapped_columns": list(report.unmapped_columns),
        "missing_required_columns": list(report.missing_required_columns),
        "valid_row_count": report.valid_row_count,
        "invalid_row_count": report.invalid_row_count,
        "duplicate_row_count": report.duplicate_row_count,
        "expected_effects": expected_effects,
    })
    batch.summary_json = json.dumps(summary, ensure_ascii=False)
    db.commit()
    db.refresh(batch)
    supplied_key = payload.model_dump().get("idempotency_key")
    return _existing_preview(
        batch,
        db=db,
        idempotency_key=supplied_key or batch.idempotency_key,
    )


@router.post("/imports/{batch_id}/confirm", response_model=ImportConfirmResponse)
def confirm_import(
    batch_id: int,
    idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
) -> ImportConfirmResponse:
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Import batch not found.")

    if idempotency_key and idempotency_key.strip():
        supplied_key = idempotency_key.strip()
        key_matches = supplied_key == batch.idempotency_key
        if isinstance(batch.owner_id, int):
            key_matches = key_matches or (
                _owner_scoped_idempotency_key(batch.owner_id, supplied_key)
                == batch.idempotency_key
            )
        if not key_matches:
            raise HTTPException(
                status_code=409,
                detail="Idempotency key does not match this import batch.",
            )
    if batch.status == "completed":
        summary = _json_dict(batch.summary_json)
        return ImportConfirmResponse(
            batch_id=batch.id,
            dataset_id=batch.dataset_version.dataset_id if batch.dataset_version else None,
            dataset_version_id=batch.dataset_version_id,
            status="completed",
            imported_count=summary.get("imported_count", 0),
            rejected_count=summary.get("rejected_count", 0),
            duplicate_count=summary.get("duplicate_count", 0),
            failed_count=summary.get("failed_count", 0),
        )
    if batch.status in {"failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="This import batch cannot be confirmed.")

    initial_summary = _json_dict(batch.summary_json)
    append_to_active = initial_summary.get("append_to_active") is True
    if append_to_active and (
        batch.dataset_version is None
        or not batch.dataset_version.is_active
        or batch.dataset_version.status != "ready"
        or batch.dataset_version.dataset is None
        or not batch.dataset_version.dataset.is_active
    ):
        raise HTTPException(
            status_code=409,
            detail="The active dataset changed after preview; preview the file again before importing.",
        )

    source_rows = (
        db.query(SourceRow)
        .filter(SourceRow.import_batch_id == batch.id)
        .all()
    )
    if initial_summary.get("category") == "business_dataset":
        priority = {
            "customers": 0,
            "leads": 1,
            "products": 2,
            "transactions": 3,
            "campaigns": 4,
            "follow_ups": 5,
        }
        source_rows.sort(
            key=lambda row: (
                priority.get(row.target_table or "", 5),
                row.source_row_number,
            )
        )
    duplicate_count = sum(
        bool(_json_dict(row.error_json).get("duplicate_kind"))
        for row in source_rows
    )
    rejected_count = sum(row.status == "rejected" for row in source_rows)
    importable_count = sum(
        bool(row.normalized_json)
        and not bool(_json_dict(row.error_json).get("duplicate_kind"))
        for row in source_rows
    )
    if importable_count == 0:
        raise HTTPException(
            status_code=422,
            detail="No importable rows remain. Correct the row errors or remove duplicates, then preview the file again.",
        )

    batch.status = "importing"
    batch.started_at = datetime.utcnow()
    try:
        for source_row in source_rows:
            if _json_dict(source_row.error_json).get("duplicate_kind"):
                source_row.status = "skipped"
                continue
            if not source_row.normalized_json:
                source_row.status = "rejected"
                continue
            normalized = json.loads(source_row.normalized_json)
            record = None
            if source_row.target_table == "leads":
                if normalized.get("created_at"):
                    normalized["created_at"] = datetime.fromisoformat(normalized["created_at"])
                record = Lead(
                    **normalized,
                    dataset_version_id=batch.dataset_version_id,
                )
            elif source_row.target_table == "customers":
                record = Customer(
                    **normalized,
                    dataset_version_id=batch.dataset_version_id,
                )
            elif source_row.target_table == "products":
                record = Product(
                    **normalized,
                    dataset_version_id=batch.dataset_version_id,
                )
            elif source_row.target_table == "transactions":
                customer_email = normalized.pop("customer_email", None)
                if normalized.get("customer_id") is None and customer_email:
                    customer = db.query(Customer).filter(
                        Customer.dataset_version_id == batch.dataset_version_id,
                        Customer.email.ilike(customer_email),
                        Customer.is_demo.is_(False),
                    ).first()
                    if customer is None:
                        raise HTTPException(
                            status_code=422,
                            detail="Transaction customer could not be resolved in this dataset.",
                        )
                    normalized["customer_id"] = customer.id
                normalized["occurred_at"] = datetime.fromisoformat(normalized["occurred_at"])
                record = Transaction(
                    **normalized,
                    dataset_version_id=batch.dataset_version_id,
                    source_row_id=source_row.id,
                )
            elif source_row.target_table == "campaigns":
                audience_customer_ids = normalized.pop("audience_customer_ids", [])
                audience_lead_ids = normalized.pop("audience_lead_ids", [])
                audience_customer_emails = normalized.pop("audience_customer_emails", [])
                audience_lead_emails = normalized.pop("audience_lead_emails", [])
                performance_metrics = normalized.pop("performance_metrics", None)
                if audience_customer_emails:
                    audience_customer_ids = [
                        record.id
                        for record in db.query(Customer.id).filter(
                            Customer.dataset_version_id == batch.dataset_version_id,
                            func.lower(Customer.email).in_(
                                [email.lower() for email in audience_customer_emails]
                            ),
                            Customer.is_demo.is_(False),
                        ).all()
                    ]
                if audience_lead_emails:
                    audience_lead_ids = [
                        record.id
                        for record in db.query(Lead.id).filter(
                            Lead.dataset_version_id == batch.dataset_version_id,
                            func.lower(Lead.email).in_(
                                [email.lower() for email in audience_lead_emails]
                            ),
                            Lead.is_demo.is_(False),
                            Lead.is_training_sample.is_(False),
                        ).all()
                    ]
                if (
                    (
                        audience_customer_emails
                        and len(audience_customer_ids) != len(audience_customer_emails)
                    )
                    or (
                        audience_lead_emails
                        and len(audience_lead_ids) != len(audience_lead_emails)
                    )
                ):
                    raise HTTPException(
                        status_code=422,
                        detail="Campaign audience could not be resolved in this dataset.",
                    )
                target_audience = normalized.pop(
                    "target_audience",
                    "Selected active-dataset audience",
                )
                campaign_name = normalized["name"]
                campaign_budget = normalized["budget"]
                brief = {
                    "campaign_name": campaign_name,
                    "business_or_product": normalized.get("content") or campaign_name,
                    "objective": normalized["objective"],
                    "target_audience": target_audience,
                    "occasion": "Imported synthetic dataset",
                    "platform": normalized["platform"],
                    "budget": campaign_budget,
                    "tone": "Friendly",
                    "audience_customer_ids": audience_customer_ids,
                    "audience_lead_ids": audience_lead_ids,
                }
                if performance_metrics is not None:
                    brief["performance_metrics"] = performance_metrics
                record = Campaign(
                    **normalized,
                    generation_metadata=json.dumps(brief, ensure_ascii=False),
                    dataset_version_id=batch.dataset_version_id,
                )
            elif source_row.target_table == "follow_ups":
                lead_email = normalized.pop("lead_email", None)
                customer_email = normalized.pop("customer_email", None)
                if lead_email:
                    lead = db.query(Lead).filter(
                        Lead.dataset_version_id == batch.dataset_version_id,
                        Lead.email.ilike(lead_email),
                        Lead.is_demo.is_(False),
                        Lead.is_training_sample.is_(False),
                    ).first()
                    if lead is None:
                        raise HTTPException(
                            status_code=422,
                            detail="Follow-up lead could not be resolved in this dataset.",
                        )
                    normalized["lead_id"] = lead.id
                if customer_email:
                    customer = db.query(Customer).filter(
                        Customer.dataset_version_id == batch.dataset_version_id,
                        Customer.email.ilike(customer_email),
                        Customer.is_demo.is_(False),
                    ).first()
                    if customer is None:
                        raise HTTPException(
                            status_code=422,
                            detail="Follow-up customer could not be resolved in this dataset.",
                        )
                    normalized["customer_id"] = customer.id
                normalized["due_at"] = datetime.fromisoformat(normalized["due_at"])
                if normalized["status"] in {"pending", "overdue"}:
                    normalized["status"] = (
                        "overdue"
                        if normalized["due_at"] < datetime.utcnow()
                        else "pending"
                    )
                record = FollowUp(
                    **normalized,
                    dataset_version_id=batch.dataset_version_id,
                )
            else:
                source_row.status = "rejected"
                rejected_count += 1
                continue
            db.add(record)
            db.flush()
            source_row.target_record_id = record.id
            if isinstance(record, Lead):
                record.source_row_id = source_row.id
            elif isinstance(record, Customer):
                record.source_row_id = source_row.id
            elif isinstance(record, Product):
                record.source_row_id = source_row.id
            source_row.status = "imported"

        if not append_to_active:
            for dataset in db.query(BusinessDataset).filter(
                BusinessDataset.is_active.is_(True),
                BusinessDataset.id != batch.dataset_version.dataset_id,
            ).all():
                dataset.is_active = False
            batch.dataset_version.dataset.is_active = True
            batch.dataset_version.dataset.updated_at = datetime.utcnow()
            for version in db.query(DatasetVersion).filter(
                DatasetVersion.dataset_id == batch.dataset_version.dataset_id
            ).all():
                version.is_active = version.id == batch.dataset_version_id
                if version.id == batch.dataset_version_id:
                    version.status = "ready"
        batch.status = "completed"
        batch.completed_at = datetime.utcnow()
        imported_count = sum(row.status == "imported" for row in source_rows)
        batch.summary_json = json.dumps({
            "imported_count": imported_count,
            "rejected_count": rejected_count,
            "duplicate_count": duplicate_count,
            "failed_count": 0,
            "valid_row_count": imported_count,
            "invalid_row_count": rejected_count,
            "duplicate_row_count": duplicate_count,
        })
        db.commit()
    except (IntegrityError, SQLAlchemyError):
        db.rollback()
        batch = db.get(ImportBatch, batch_id)
        if batch is not None:
            batch.status = "failed"
            batch.completed_at = datetime.utcnow()
            batch.error_json = json.dumps({"errors": ["Import transaction failed."]})
            batch.summary_json = json.dumps({
                "imported_count": 0,
                "rejected_count": rejected_count,
                "duplicate_count": duplicate_count,
                "failed_count": len(source_rows),
            })
            for source_row in db.query(SourceRow).filter(SourceRow.import_batch_id == batch.id).all():
                if source_row.status != "rejected":
                    source_row.status = "failed"
            db.commit()
        raise HTTPException(status_code=500, detail="Import failed and was rolled back.") from None

    return ImportConfirmResponse(
        batch_id=batch.id,
        dataset_id=batch.dataset_version.dataset_id,
        dataset_version_id=batch.dataset_version_id,
        status="completed",
        imported_count=imported_count,
        rejected_count=rejected_count,
        duplicate_count=duplicate_count,
        failed_count=0,
    )
