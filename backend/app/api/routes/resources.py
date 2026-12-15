from typing import Any, TypeVar
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import (
    BusinessSetting as BusinessSettingModel,
    Campaign as CampaignModel,
    Conversation as ConversationModel,
    Customer as CustomerModel,
    Product as ProductModel,
)
from app.schemas.entities import (
    BusinessSettingCreate,
    BusinessSettingUpdate,
    CampaignCreate,
    CampaignUpdate,
    ConversationCreate,
    ConversationUpdate,
    CustomerCreate,
    CustomerUpdate,
    Customer,
    ProductCreate,
    ProductUpdate,
    Product,
    Campaign,
    Conversation,
    BusinessSetting,
)
from app.services.campaign_image_storage import (
    CampaignImageStorageError,
    CampaignNotFoundError,
    delete_campaign_with_images,
)
from app.services.dataset_context import resolve_dataset_context

router = APIRouter()
TCreate = TypeVar("TCreate", bound=BaseModel)
TUpdate = TypeVar("TUpdate", bound=BaseModel)


def register_crud(
    prefix: str,
    model: Any,
    create_schema: type[TCreate],
    update_schema: type[TUpdate],
    response_schema: type[BaseModel],
    name_field: str = "name",
) -> None:
    @router.get(prefix, response_model=list[response_schema])
    def list_records(
        db: Session = Depends(get_db),
        demo: bool | None = Query(default=None, description="Filter demo records"),
        dataset_version_id: int | None = Query(default=None, ge=1),
        search: str | None = Query(default=None, max_length=120),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ):
        query = db.query(model)
        if dataset_version_id is not None and hasattr(model, "dataset_version_id"):
            query = query.filter(model.dataset_version_id == dataset_version_id)
        if demo is not None:
            query = query.filter(model.is_demo == demo)
        if search:
            column = getattr(model, name_field, None)
            if column is not None:
                query = query.filter(column.ilike(f"%{search}%"))
        return query.offset(offset).limit(limit).all()

    @router.post(prefix, response_model=response_schema, status_code=status.HTTP_201_CREATED)
    def create_record(payload: create_schema, db: Session = Depends(get_db)):  # type: ignore[valid-type]
        values = payload.model_dump()
        if hasattr(model, "dataset_version_id"):
            context = resolve_dataset_context(db)
            if context is not None:
                values["dataset_version_id"] = context.id
        record = model(**values)
        db.add(record)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="A conflicting record already exists") from exc
        db.refresh(record)
        return record

    @router.get(f"{prefix}/{{record_id}}", response_model=response_schema)
    def get_record(record_id: int, db: Session = Depends(get_db)):
        record = db.get(model, record_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"{model.__name__} not found")
        return record

    @router.patch(f"{prefix}/{{record_id}}", response_model=response_schema)
    def update_record(record_id: int, payload: update_schema, db: Session = Depends(get_db)):  # type: ignore[valid-type]
        record = db.get(model, record_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"{model.__name__} not found")
        for field, value in payload.model_dump(exclude_unset=True).items():
            setattr(record, field, value)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="A conflicting record already exists") from exc
        db.refresh(record)
        return record

    @router.delete(f"{prefix}/{{record_id}}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_record(record_id: int, db: Session = Depends(get_db)):
        record = db.get(model, record_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"{model.__name__} not found")
        if model is CampaignModel:
            try:
                delete_campaign_with_images(db, record_id)
            except CampaignNotFoundError as exc:
                raise HTTPException(status_code=404, detail="Campaign not found") from exc
            except CampaignImageStorageError as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            return None
        db.delete(record)
        db.commit()
        return None


register_crud("/customers", CustomerModel, CustomerCreate, CustomerUpdate, Customer)
register_crud("/products", ProductModel, ProductCreate, ProductUpdate, Product)
register_crud("/campaigns", CampaignModel, CampaignCreate, CampaignUpdate, Campaign)
register_crud("/conversations", ConversationModel, ConversationCreate, ConversationUpdate, Conversation)
register_crud("/settings", BusinessSettingModel, BusinessSettingCreate,
              BusinessSettingUpdate, BusinessSetting, name_field="key")
