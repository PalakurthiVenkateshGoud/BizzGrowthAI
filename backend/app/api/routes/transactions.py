from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import Customer, Transaction as TransactionModel
from app.schemas.entities import Transaction, TransactionCreate, TransactionUpdate
from app.services.dataset_context import resolve_dataset_context

router = APIRouter()


def _resolve_version(
    db: Session,
    dataset_version_id: int | None,
):
    version = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    return version


def _validate_customer(
    db: Session,
    customer_id: int,
    dataset_version_id: int | None,
) -> None:
    query = db.query(Customer).filter(Customer.id == customer_id)
    if dataset_version_id is not None:
        query = query.filter(Customer.dataset_version_id == dataset_version_id)
    elif db.query(Customer.id).filter(
        Customer.id == customer_id,
        Customer.dataset_version_id.is_not(None),
    ).first():
        raise HTTPException(status_code=404, detail="Customer not found.")
    if query.first() is None:
        raise HTTPException(status_code=404, detail="Customer not found.")


@router.get("/transactions", response_model=list[Transaction])
def list_transactions(
    db: Session = Depends(get_db),
    dataset_version_id: int | None = Query(default=None, ge=1),
    demo: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[TransactionModel]:
    context = _resolve_version(db, dataset_version_id)
    selected_version_id = context.id if context is not None else None
    query = db.query(TransactionModel)
    if selected_version_id is not None:
        query = query.filter(TransactionModel.dataset_version_id == selected_version_id)
    else:
        query = query.filter(TransactionModel.dataset_version_id.is_(None))
    if demo is not None:
        query = query.filter(TransactionModel.is_demo == demo)
    return query.order_by(TransactionModel.occurred_at.desc()).offset(offset).limit(limit).all()


@router.post(
    "/transactions",
    response_model=Transaction,
    status_code=status.HTTP_201_CREATED,
)
def create_transaction(
    payload: TransactionCreate,
    db: Session = Depends(get_db),
) -> TransactionModel:
    context = _resolve_version(db, payload.dataset_version_id)
    if context is None:
        context = resolve_dataset_context(db)
    dataset_version_id = context.id if context is not None else None
    _validate_customer(db, payload.customer_id, dataset_version_id)

    values = payload.model_dump(exclude={"dataset_version_id"})
    record = TransactionModel(
        **values,
        dataset_version_id=dataset_version_id,
        is_demo=False,
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A conflicting transaction already exists.",
        ) from exc
    db.refresh(record)
    return record


@router.patch("/transactions/{record_id}", response_model=Transaction)
def update_transaction(
    record_id: int,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
) -> TransactionModel:
    record = db.query(TransactionModel).filter(
        TransactionModel.id == record_id,
    ).first()
    if record is None:
        raise HTTPException(status_code=404, detail="Transaction not found.")

    values = payload.model_dump(exclude_unset=True)
    if "customer_id" in values:
        _validate_customer(db, values["customer_id"], record.dataset_version_id)
    for field, value in values.items():
        setattr(record, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A conflicting transaction already exists.",
        ) from exc
    db.refresh(record)
    return record
