from sqlalchemy.orm import Session

from app.models import BusinessDataset, DatasetVersion


def resolve_dataset_context(
    db: Session,
    *,
    dataset_version_id: int | None = None,
) -> DatasetVersion | None:
    if dataset_version_id is not None:
        version = db.get(DatasetVersion, dataset_version_id)
        if version is None:
            return None
        if version.status not in {"ready", "draft", "importing"}:
            return None
        return version

    active_dataset = (
        db.query(BusinessDataset)
        .filter(BusinessDataset.is_active.is_(True))
        .order_by(BusinessDataset.updated_at.desc(), BusinessDataset.id.desc())
        .first()
    )
    if active_dataset is None:
        return None
    return (
        db.query(DatasetVersion)
        .filter(
            DatasetVersion.dataset_id == active_dataset.id,
            DatasetVersion.is_active.is_(True),
            DatasetVersion.status == "ready",
        )
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )


def apply_dataset_scope(query, model, dataset_version_id: int | None):
    if dataset_version_id is None:
        return query
    if not hasattr(model, "dataset_version_id"):
        return query
    return query.filter(model.dataset_version_id == dataset_version_id)


def build_dataset_context(db: Session, dataset_version_id: int | None) -> dict:
    context_version = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if context_version is None:
        return {
            "status": "insufficient_data",
            "dataset_version_id": dataset_version_id,
            "limits": ["No ready active dataset version is available."],
            "leads": [],
            "customers": [],
            "products": [],
        }

    from app.models import Customer, Lead, Product

    leads = (
        db.query(Lead)
        .filter(
            Lead.dataset_version_id == context_version.id,
            Lead.source_row_id.is_not(None),
            Lead.is_demo.is_(False),
        )
        .order_by(Lead.id.asc())
        .limit(100)
        .all()
    )
    customers = (
        db.query(Customer)
        .filter(
            Customer.dataset_version_id == context_version.id,
            Customer.source_row_id.is_not(None),
            Customer.is_demo.is_(False),
        )
        .order_by(Customer.id.asc())
        .limit(100)
        .all()
    )
    products = (
        db.query(Product)
        .filter(
            Product.dataset_version_id == context_version.id,
            Product.source_row_id.is_not(None),
            Product.is_demo.is_(False),
        )
        .order_by(Product.id.asc())
        .limit(100)
        .all()
    )
    return {
        "status": "available" if leads or customers or products else "insufficient_data",
        "dataset_version_id": context_version.id,
        "dataset_id": context_version.dataset_id,
        "limits": [
            "Only source-linked, non-demo imported records are included.",
            "Stored calculations and unavailable metrics must not be fabricated.",
        ],
        "leads": [
            {
                "id": lead.id,
                "name": lead.name,
                "status": lead.status,
                "source": lead.source,
                "engagement_score": lead.engagement_score,
            }
            for lead in leads
        ],
        "customers": [
            {
                "id": customer.id,
                "name": customer.name,
                "segment": customer.segment,
                "sentiment": customer.sentiment,
                "lifetime_value": customer.lifetime_value,
            }
            for customer in customers
        ],
        "products": [
            {
                "id": product.id,
                "name": product.name,
                "category": product.category,
                "price": product.price,
                "in_stock": product.in_stock,
            }
            for product in products
        ],
    }
