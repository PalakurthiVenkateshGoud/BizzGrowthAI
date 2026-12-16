from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import (
    BusinessDataset,
    BusinessSetting,
    Campaign,
    Conversation,
    Customer,
    DatasetAuditRecord,
    DatasetVersion,
    FollowUp,
    ImportBatch,
    Lead,
    MLWorkflow,
    Product,
    SocialPost,
    SocialPostImage,
    SourceRow,
    Transaction,
    UploadedFile,
)
from app.services.campaign_image_storage import delete_campaign_with_images
from app.services.ownership import AUTHENTICATED_USER_ID_KEY

router = APIRouter()


@router.get("/seed/status")
def seed_status(db: Session = Depends(get_db)):
    demo_dataset_versions = (
        select(DatasetVersion.id)
        .join(BusinessDataset, BusinessDataset.id == DatasetVersion.dataset_id)
        .where(BusinessDataset.is_demo.is_(True))
    )

    def count_sample_records(model):
        query = db.query(model)
        conditions = []
        if hasattr(model, "is_demo"):
            conditions.append(model.is_demo.is_(True))
        if hasattr(model, "dataset_version_id"):
            conditions.append(model.dataset_version_id.in_(demo_dataset_versions))
        return query.filter(or_(*conditions)).count() if conditions else 0

    return {
        "demo": True,
        "counts": {
            "leads": count_sample_records(Lead),
            "customers": count_sample_records(Customer),
            "products": count_sample_records(Product),
            "transactions": count_sample_records(Transaction),
            "campaigns": count_sample_records(Campaign),
            "follow_ups": count_sample_records(FollowUp),
            "conversations": count_sample_records(Conversation),
            "business_settings": count_sample_records(BusinessSetting),
            "datasets": db.query(BusinessDataset).filter(BusinessDataset.is_demo.is_(True)).count(),
        },
    }


@router.delete("/seed/sample-data", status_code=status.HTTP_200_OK)
def remove_sample_data(db: Session = Depends(get_db)):
    """Remove records explicitly marked as demo plus records in demo datasets."""
    user_id = db.info.get(AUTHENTICATED_USER_ID_KEY)
    if not isinstance(user_id, int):
        raise HTTPException(status_code=401, detail="Authentication required.")

    demo_dataset_ids = [
        record.id
        for record in db.query(BusinessDataset.id)
        .filter(BusinessDataset.is_demo.is_(True))
        .all()
    ]
    version_query = db.query(DatasetVersion.id)
    if demo_dataset_ids:
        version_query = version_query.filter(DatasetVersion.dataset_id.in_(demo_dataset_ids))
    else:
        version_query = version_query.filter(DatasetVersion.id == -1)
    version_ids = [record.id for record in version_query.all()]
    counts: dict[str, int] = {}

    batch_ids = [
        item.id for item in db.query(ImportBatch.id)
        .filter(ImportBatch.dataset_version_id.in_(version_ids or [-1])).all()
    ]
    if version_ids:
        # Source rows point back to imported records, so provenance is removed first.
        db.query(SourceRow).filter(SourceRow.dataset_version_id.in_(version_ids)).delete(synchronize_session=False)
        db.query(UploadedFile).filter(UploadedFile.import_batch_id.in_(batch_ids or [-1])).delete(synchronize_session=False)
        db.query(ImportBatch).filter(ImportBatch.dataset_version_id.in_(version_ids)).delete(synchronize_session=False)
        db.query(MLWorkflow).filter(MLWorkflow.dataset_version_id.in_(version_ids)).delete(synchronize_session=False)
        db.query(DatasetAuditRecord).filter(
            (DatasetAuditRecord.dataset_id.in_(demo_dataset_ids or [-1]))
            | (DatasetAuditRecord.dataset_version_id.in_(version_ids))
        ).delete(synchronize_session=False)

    def is_sample(model):
        query = db.query(model)
        if hasattr(model, "is_demo"):
            conditions = [model.is_demo.is_(True)]
            if version_ids and hasattr(model, "dataset_version_id"):
                conditions.append(model.dataset_version_id.in_(version_ids))
            from sqlalchemy import or_
            query = query.filter(or_(*conditions))
        elif version_ids and hasattr(model, "dataset_version_id"):
            query = query.filter(model.dataset_version_id.in_(version_ids))
        else:
            query = query.filter(model.id == -1)
        return query

    follow_up_query = is_sample(FollowUp)
    counts["follow_ups"] = follow_up_query.count()
    follow_up_query.delete(synchronize_session=False)

    transaction_query = is_sample(Transaction)
    counts["transactions"] = transaction_query.count()
    transaction_query.delete(synchronize_session=False)

    social_post_query = is_sample(SocialPost)
    social_post_ids = [record.id for record in social_post_query.all()]
    counts["social_posts"] = len(social_post_ids)
    if social_post_ids:
        db.query(SocialPostImage).filter(
            SocialPostImage.social_post_id.in_(social_post_ids)
        ).delete(synchronize_session=False)
        social_post_query.delete(synchronize_session=False)

    campaign_query = is_sample(Campaign)
    campaign_ids = [record.id for record in campaign_query.all()]
    counts["campaigns"] = len(campaign_ids)
    for campaign_id in campaign_ids:
        delete_campaign_with_images(db, campaign_id)

    for model, label in (
        (Lead, "leads"),
        (Customer, "customers"),
        (Product, "products"),
        (Conversation, "conversations"),
        (BusinessSetting, "business_settings"),
    ):
        query = is_sample(model)
        counts[label] = query.count()
        query.delete(synchronize_session=False)

    if version_ids:
        db.query(DatasetVersion).filter(DatasetVersion.id.in_(version_ids)).delete(synchronize_session=False)
    if demo_dataset_ids:
        db.query(BusinessDataset).filter(BusinessDataset.id.in_(demo_dataset_ids)).delete(synchronize_session=False)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"status": "removed", "deleted_counts": counts}
