from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import BusinessDataset, DatasetVersion, FollowUp, Lead as LeadModel
from app.schemas.entities import Lead, LeadCreate, LeadUpdate
from app.services.lead_scoring import LeadScoringModel, model_for_session
from app.services.dataset_context import resolve_dataset_context

router = APIRouter()


def _apply_prediction(record: LeadModel, db: Session) -> bool:
    model = model_for_session(db, dataset_version_id=record.dataset_version_id)
    if not model.is_ready:
        return False
    prediction = model.predict(record)
    record.score = prediction["score"]
    record.conversion_probability = prediction["conversion_probability"]
    record.classification = prediction["classification"]
    return True


def _training_counts(
    db: Session,
    dataset_version_id: int | None,
) -> dict[str, int]:
    query = db.query(LeadModel).filter(
        LeadModel.status.in_(("converted", "lost")),
        LeadModel.is_demo.is_(False),
        LeadModel.is_training_sample.is_(False),
    ).outerjoin(
        DatasetVersion,
        LeadModel.dataset_version_id == DatasetVersion.id,
    ).outerjoin(
        BusinessDataset,
        DatasetVersion.dataset_id == BusinessDataset.id,
    ).filter(
        or_(LeadModel.dataset_version_id.is_(None), BusinessDataset.is_demo.is_(False))
    )
    if dataset_version_id is not None:
        query = query.filter(
            LeadModel.dataset_version_id == dataset_version_id,
            LeadModel.source_row_id.is_not(None),
        )
    records = query.all()
    converted = sum(record.status == "converted" for record in records)
    lost = sum(record.status == "lost" for record in records)
    return {"converted": converted, "lost": lost, "total": len(records)}


@router.get("/leads/model/status")
def model_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    context = resolve_dataset_context(db)
    dataset_version_id = context.id if context is not None else None
    model = model_for_session(db, dataset_version_id=dataset_version_id)
    if model.last_result is not None:
        return model.last_result
    if model.metrics is not None:
        return {
            "status": "trained",
            "model_ready": True,
            "sample_counts": _training_counts(db, dataset_version_id),
            "evaluation": model.metrics,
        }
    return {
        "status": "not_trained",
        "model_ready": False,
        "sample_counts": _training_counts(db, dataset_version_id),
        "message": "Train the model to score leads.",
    }


@router.post("/leads/model/train")
def train_model(
    dataset_version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    context = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and context is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    if context is not None and context.status != "ready":
        raise HTTPException(status_code=409, detail="Dataset version is not ready")
    selected_version_id = context.id if context is not None else None
    model = model_for_session(db, dataset_version_id=selected_version_id)
    result = model.train(
        db,
        dataset_version_id=selected_version_id,
    )
    if result["model_ready"]:
        query = db.query(LeadModel).filter(
            LeadModel.status.notin_(("converted", "lost")),
            LeadModel.is_training_sample.is_(False),
        )
        if selected_version_id is not None:
            query = query.filter(
                LeadModel.dataset_version_id == selected_version_id,
                LeadModel.source_row_id.is_not(None),
            )
        for record in query.all():
            _apply_prediction(record, db)
        db.commit()
    return result


@router.post("/leads/score")
def score_open_leads(
    dataset_version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    context = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and context is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    selected_version_id = context.id if context is not None else None
    model = model_for_session(db, dataset_version_id=selected_version_id)
    if not model.is_ready:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Lead scoring model is not trained. Train it with enough Converted and Lost outcomes first.",
        )
    query = db.query(LeadModel).filter(
        LeadModel.status.notin_(("converted", "lost")),
        LeadModel.is_training_sample.is_(False),
    )
    if selected_version_id is not None:
        query = query.filter(
            LeadModel.dataset_version_id == selected_version_id,
            LeadModel.source_row_id.is_not(None),
        )
    records = query.all()
    for record in records:
        _apply_prediction(record, db)
    db.commit()
    return {"scored": len(records), "model_ready": True}


@router.get("/leads/prioritized", response_model=list[Lead])
def prioritized_leads(
    db: Session = Depends(get_db),
    dataset_version_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
) -> list[LeadModel]:
    context = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and context is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    query = db.query(LeadModel).filter(
        LeadModel.is_training_sample.is_(False),
        LeadModel.is_demo.is_(False),
        LeadModel.status.notin_(("converted", "lost")),
        LeadModel.conversion_probability.is_not(None),
    )
    if context is not None:
        query = query.filter(LeadModel.dataset_version_id == context.id)
    return query.order_by(LeadModel.conversion_probability.desc()).limit(limit).all()


@router.get("/leads", response_model=list[Lead])
def list_leads(
    db: Session = Depends(get_db),
    dataset_version_id: int | None = Query(default=None, ge=1),
    demo: bool | None = Query(default=None, description="Filter demo records"),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    include_training_data: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[LeadModel]:
    query = db.query(LeadModel)
    context = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and context is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    if context is not None:
        query = query.filter(LeadModel.dataset_version_id == context.id)
    if not include_training_data:
        query = query.filter(LeadModel.is_training_sample.is_(False))
    if demo is not None:
        query = query.filter(LeadModel.is_demo == demo)
    if status_filter:
        query = query.filter(LeadModel.status == status_filter)
    if search:
        query = query.filter(or_(
            LeadModel.name.ilike(f"%{search}%"),
            LeadModel.email.ilike(f"%{search}%"),
            LeadModel.source.ilike(f"%{search}%"),
        ))
    return query.order_by(LeadModel.created_at.desc()).offset(offset).limit(limit).all()


@router.post("/leads", response_model=Lead, status_code=status.HTTP_201_CREATED)
def create_lead(payload: LeadCreate, db: Session = Depends(get_db)) -> LeadModel:
    values = payload.model_dump()
    context = resolve_dataset_context(db)
    if context is not None:
        values["dataset_version_id"] = context.id
    record = LeadModel(**values, score=0, classification="Cold")
    db.add(record)
    db.flush()
    _apply_prediction(record, db)
    db.commit()
    db.refresh(record)
    return record


@router.post("/leads/{record_id}/score", response_model=Lead)
def score_lead(record_id: int, db: Session = Depends(get_db)) -> LeadModel:
    record = db.get(LeadModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    if not _apply_prediction(record, db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Lead scoring model is not trained. Train it with enough Converted and Lost outcomes first.",
        )
    db.commit()
    db.refresh(record)
    return record


@router.get("/leads/{record_id}", response_model=Lead)
def get_lead(record_id: int, db: Session = Depends(get_db)) -> LeadModel:
    record = db.get(LeadModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return record


@router.patch("/leads/{record_id}", response_model=Lead)
def update_lead(
    record_id: int,
    payload: LeadUpdate,
    db: Session = Depends(get_db),
) -> LeadModel:
    record = db.get(LeadModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(record, field, value)
    if {"source", "engagement_score"} & changes.keys() and record.status not in {"converted", "lost"}:
        model = model_for_session(db, dataset_version_id=record.dataset_version_id)
        if model.is_ready:
            _apply_prediction(record, db)
        else:
            record.score = 0
            record.classification = "Cold"
            record.conversion_probability = None
    db.commit()
    db.refresh(record)
    return record


@router.delete("/leads/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lead(record_id: int, db: Session = Depends(get_db)) -> None:
    record = db.get(LeadModel, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    (
        db.query(FollowUp)
        .filter(
            FollowUp.lead_id == record.id,
            FollowUp.owner_id == record.owner_id,
            FollowUp.dataset_version_id == record.dataset_version_id,
        )
        .delete(synchronize_session=False)
    )
    db.delete(record)
    db.commit()
