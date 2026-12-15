import hashlib
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import (
    BusinessDataset,
    Customer,
    DatasetVersion,
    ImportBatch,
    Lead,
    Product,
    SourceRow,
    UploadedFile,
)
from app.schemas.imports import ImportConfirmResponse, ImportPreviewResponse, ImportSourceRowResponse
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
        if source_row.target_table in {"leads", "customers", "products"}:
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
    return ImportPreviewResponse(
        batch_id=batch.id,
        idempotency_key=batch.idempotency_key,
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


@router.post("/imports/preview", response_model=ImportPreviewResponse)
async def preview_import(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
    category: ImportCategory | None = None,
    dataset_name: str = Query(default="Imported Dataset", min_length=1, max_length=160),
    idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
) -> ImportPreviewResponse:
    content = await request.body()
    if len(content) > MAX_FILE_BYTES_EXACT:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit.")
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
    stable_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else (
        f"{digest}-{detected}"
    )
    if len(stable_key) > 128:
        stable_key = stable_key[:128]

    existing = db.query(ImportBatch).filter(
        ImportBatch.idempotency_key == stable_key
    ).first()
    if existing is not None:
        return _existing_preview(existing, db=db)

    report = validate_and_normalize_rows(
        db=db,
        category=detected,
        headers=headers,
        rows=rows,
    )
    expected_effects = {
        "create": report.valid_row_count - report.duplicate_row_count,
        "reject": report.invalid_row_count,
        "duplicate": report.duplicate_row_count,
    }

    dataset = BusinessDataset(
        name=dataset_name,
        description="Source-backed import dataset",
        is_active=True,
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
            target_table=detected if result.normalized else None,
            target_record_id=None,
            status="validated" if result.normalized and not duplicate_kind else ("rejected" if result.errors else "skipped"),
            error_json=json.dumps({
                "errors": list(result.errors),
                "warnings": list(result.warnings),
                "transformations": list(result.transformations),
                "duplicate_kind": duplicate_kind,
            }),
        )
        db.add(source_row)

    try:
        db.commit()
        db.refresh(batch)
    except (IntegrityError, SQLAlchemyError):
        db.rollback()
        raise HTTPException(status_code=409, detail="Could not create the import preview.") from None

    return _existing_preview(batch, db=db)


@router.post("/imports/{batch_id}/confirm", response_model=ImportConfirmResponse)
def confirm_import(
    batch_id: int,
    idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db),
) -> ImportConfirmResponse:
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Import batch not found.")

    if idempotency_key and idempotency_key.strip() != batch.idempotency_key:
        raise HTTPException(status_code=409, detail="Idempotency key does not match this import batch.")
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

    source_rows = (
        db.query(SourceRow)
        .filter(SourceRow.import_batch_id == batch.id)
        .all()
    )
    invalid_count = sum(
        row.status == "rejected"
        or (
            row.error_json
            and "duplicate_kind" in row.error_json
            and json.loads(row.error_json).get("duplicate_kind") is not None
        )
        for row in source_rows
    )
    duplicate_count = sum(
        bool(
            row.error_json
            and json.loads(row.error_json).get("duplicate_kind")
        )
        for row in source_rows
    )
    rejected_count = sum(row.status == "rejected" for row in source_rows)
    if invalid_count > 0:
        raise HTTPException(
            status_code=422,
            detail="Import was not confirmed because invalid or duplicate rows were found.",
        )

    batch.status = "importing"
    batch.started_at = datetime.utcnow()
    try:
        for source_row in source_rows:
            if not source_row.normalized_json:
                source_row.status = "rejected"
                continue
            normalized = json.loads(source_row.normalized_json)
            record = None
            if source_row.target_table == "leads":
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
