import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import (
    BusinessDataset,
    DatasetAuditRecord,
    DatasetVersion,
    ImportBatch,
    SourceRow,
    UploadedFile,
)

router = APIRouter()


def _audit(
    db: Session,
    *,
    dataset_id: int | None,
    dataset_version_id: int | None,
    action: str,
    details: dict,
) -> None:
    db.add(DatasetAuditRecord(
        dataset_id=dataset_id,
        dataset_version_id=dataset_version_id,
        action=action,
        details_json=json.dumps(details, ensure_ascii=False),
    ))


@router.get("/datasets")
def list_datasets(
    db: Session = Depends(get_db),
    include_archived: bool = False,
) -> list[dict]:
    query = db.query(BusinessDataset)
    if not include_archived:
        query = query.filter(
            or_(
                BusinessDataset.is_active.is_(True),
                BusinessDataset.is_demo.is_(True),
            )
        )
    datasets = query.order_by(BusinessDataset.created_at.desc()).all()
    return [
        {
            "id": dataset.id,
            "name": dataset.name,
            "description": dataset.description,
            "is_active": dataset.is_active,
            "is_demo": dataset.is_demo,
            "created_at": dataset.created_at,
            "updated_at": dataset.updated_at,
            "version_count": len(dataset.versions),
        }
        for dataset in datasets
    ]


@router.get("/datasets/{dataset_id}")
def get_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
) -> dict:
    dataset = db.get(BusinessDataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.desc())
        .all()
    )
    result = []
    for version in versions:
        batches = (
            db.query(ImportBatch)
            .filter(ImportBatch.dataset_version_id == version.id)
            .order_by(ImportBatch.created_at.desc())
            .all()
        )
        batch_ids = [batch.id for batch in batches]
        file_count = (
            db.query(UploadedFile)
            .filter(UploadedFile.import_batch_id.in_(batch_ids))
            .count()
            if batch_ids
            else 0
        )
        source_row_count = (
            db.query(SourceRow)
            .filter(SourceRow.dataset_version_id == version.id)
            .count()
        )
        result.append({
            "id": version.id,
            "version_number": version.version_number,
            "status": version.status,
            "is_active": version.is_active,
            "created_at": version.created_at,
            "updated_at": version.updated_at,
            "import_batch_count": len(batches),
            "uploaded_file_count": file_count,
            "source_row_count": source_row_count,
        })
    return {
        "id": dataset.id,
        "name": dataset.name,
        "description": dataset.description,
        "is_active": dataset.is_active,
        "is_demo": dataset.is_demo,
        "created_at": dataset.created_at,
        "updated_at": dataset.updated_at,
        "versions": result,
    }


@router.patch("/datasets/{dataset_id}")
def update_dataset(
    dataset_id: int,
    payload: dict,
    db: Session = Depends(get_db),
) -> dict:
    dataset = db.get(BusinessDataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    allowed = {"name", "description"}
    unknown = set(payload) - allowed
    if unknown:
        raise HTTPException(status_code=422, detail="Unsupported dataset update field.")
    if "name" in payload:
        name = payload["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 160:
            raise HTTPException(status_code=422, detail="Dataset name is invalid.")
        dataset.name = name.strip()
    if "description" in payload:
        description = payload["description"]
        if description is not None and (
            not isinstance(description, str)
            or len(description) > 10_000
        ):
            raise HTTPException(status_code=422, detail="Dataset description is invalid.")
        dataset.description = description
    dataset.updated_at = datetime.utcnow()
    _audit(
        db,
        dataset_id=dataset.id,
        dataset_version_id=None,
        action="dataset_updated",
        details={"name": dataset.name, "description": dataset.description},
    )
    db.commit()
    db.refresh(dataset)
    return {
        "id": dataset.id,
        "name": dataset.name,
        "description": dataset.description,
        "is_active": dataset.is_active,
    }


@router.get("/datasets/{dataset_id}/history")
def get_dataset_history(
    dataset_id: int,
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    if db.get(BusinessDataset, dataset_id) is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    audit = (
        db.query(DatasetAuditRecord)
        .filter(DatasetAuditRecord.dataset_id == dataset_id)
        .order_by(DatasetAuditRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": record.id,
            "dataset_version_id": record.dataset_version_id,
            "action": record.action,
            "details": json.loads(record.details_json) if record.details_json else {},
            "created_at": record.created_at,
        }
        for record in audit
    ]


@router.post("/datasets/{dataset_id}/versions/{version_id}/activate")
def activate_dataset_version(
    dataset_id: int,
    version_id: int,
    db: Session = Depends(get_db),
) -> dict:
    dataset = db.get(BusinessDataset, dataset_id)
    version = db.get(DatasetVersion, version_id)
    if dataset is None or version is None or version.dataset_id != dataset.id:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    if version.status != "ready":
        raise HTTPException(status_code=409, detail="Only a ready dataset version can be activated.")
    try:
        db.query(BusinessDataset).filter(
            BusinessDataset.is_active.is_(True),
            BusinessDataset.id != dataset.id,
        ).update({BusinessDataset.is_active: False})
        db.query(DatasetVersion).filter(
            DatasetVersion.dataset_id == dataset.id
        ).update({DatasetVersion.is_active: False})
        dataset.is_active = True
        version.is_active = True
        dataset.updated_at = datetime.utcnow()
        _audit(
            db,
            dataset_id=dataset.id,
            dataset_version_id=version.id,
            action="dataset_version_activated",
            details={"version_number": version.version_number},
        )
        db.commit()
        db.refresh(version)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Could not activate dataset version.") from None
    return {
        "dataset_id": dataset.id,
        "dataset_version_id": version.id,
        "status": "activated",
        "version_number": version.version_number,
    }


@router.post("/datasets/{dataset_id}/archive")
def archive_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
) -> dict:
    dataset = db.get(BusinessDataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    dataset.is_active = False
    for version in db.query(DatasetVersion).filter(
        DatasetVersion.dataset_id == dataset.id
    ).all():
        version.is_active = False
        if version.status == "ready":
            version.status = "archived"
    _audit(
        db,
        dataset_id=dataset.id,
        dataset_version_id=None,
        action="dataset_archived",
        details={"preserved_imported_records": True},
    )
    db.commit()
    return {"dataset_id": dataset.id, "status": "archived"}


@router.post("/datasets/{dataset_id}/restore")
def restore_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
) -> dict:
    dataset = db.get(BusinessDataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    db.query(BusinessDataset).filter(
        BusinessDataset.is_active.is_(True),
        BusinessDataset.id != dataset.id,
    ).update({BusinessDataset.is_active: False})
    dataset.is_active = True
    versions = (
        db.query(DatasetVersion)
        .filter(
            DatasetVersion.dataset_id == dataset.id,
            DatasetVersion.status.in_(("ready", "archived")),
        )
        .order_by(DatasetVersion.version_number.desc(), DatasetVersion.id.desc())
        .all()
    )
    active_version = versions[0] if versions else None
    for version in versions:
        if version.status == "archived":
            version.status = "ready"
        version.is_active = version is active_version
    dataset.updated_at = datetime.utcnow()
    _audit(
        db,
        dataset_id=dataset.id,
        dataset_version_id=None,
        action="dataset_restored",
        details={},
    )
    db.commit()
    return {"dataset_id": dataset.id, "status": "active"}
