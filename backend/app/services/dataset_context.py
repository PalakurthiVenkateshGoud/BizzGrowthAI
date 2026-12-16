import json
import re
from collections import Counter, defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import (
    BusinessDataset,
    Campaign,
    Customer,
    DatasetVersion,
    FollowUp,
    Lead,
    Product,
    Transaction,
)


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


def build_marketing_dataset_context(
    db: Session,
    dataset_version_id: int | None,
) -> dict[str, object] | None:
    context_version = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if context_version is None:
        return None
    if context_version.dataset.is_demo:
        return None

    leads = (
        db.query(Lead)
        .filter(
            Lead.dataset_version_id == context_version.id,
            Lead.is_training_sample.is_(False),
            Lead.is_demo.is_(False),
        )
        .all()
    )
    customers = (
        db.query(Customer)
        .filter(
            Customer.dataset_version_id == context_version.id,
            Customer.is_demo.is_(False),
        )
        .all()
    )
    transactions = (
        db.query(Transaction)
        .filter(
            Transaction.dataset_version_id == context_version.id,
            Transaction.is_demo.is_(False),
        )
        .all()
    )
    campaigns = (
        db.query(Campaign)
        .filter(
            Campaign.dataset_version_id == context_version.id,
            Campaign.is_demo.is_(False),
        )
        .order_by(Campaign.id.asc())
        .limit(20)
        .all()
    )
    follow_ups = (
        db.query(FollowUp)
        .filter(
            FollowUp.dataset_version_id == context_version.id,
            FollowUp.is_demo.is_(False),
        )
        .all()
    )
    revenue_by_currency: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"gross_sales": Decimal("0"), "refunds": Decimal("0")}
    )
    for transaction in transactions:
        if transaction.status == "completed":
            revenue_by_currency[transaction.currency]["gross_sales"] += transaction.amount
        elif transaction.status == "refunded":
            revenue_by_currency[transaction.currency]["refunds"] += transaction.amount

    return {
        "dataset_name": context_version.dataset.name,
        "record_counts": {
            "leads": len(leads),
            "customers": len(customers),
            "transactions": len(transactions),
            "campaigns": (
                db.query(Campaign.id)
                .filter(
                    Campaign.dataset_version_id == context_version.id,
                    Campaign.is_demo.is_(False),
                )
                .count()
            ),
            "follow_ups": len(follow_ups),
        },
        "leads_by_status": dict(Counter(lead.status for lead in leads)),
        "leads_by_source": dict(Counter(lead.source for lead in leads)),
        "customers_by_segment": dict(Counter(customer.segment for customer in customers)),
        "customers_by_sentiment": dict(Counter(customer.sentiment for customer in customers)),
        "transactions_by_status": dict(Counter(transaction.status for transaction in transactions)),
        "revenue_by_currency": {
            currency: {
                "gross_sales": str(values["gross_sales"]),
                "refunds": str(values["refunds"]),
                "net_sales": str(values["gross_sales"] - values["refunds"]),
            }
            for currency, values in sorted(revenue_by_currency.items())
        },
        "campaigns": [
            {
                "name": campaign.name,
                "objective": campaign.objective,
                "platform": campaign.platform,
                "status": campaign.status,
                "performance_metrics": _campaign_metadata(campaign).get(
                    "performance_metrics",
                    {},
                ),
            }
            for campaign in campaigns
        ],
        "follow_ups_by_status": dict(Counter(item.status for item in follow_ups)),
        "follow_ups_by_priority": dict(Counter(item.priority for item in follow_ups)),
    }


def _campaign_metadata(campaign: Campaign) -> dict:
    try:
        metadata = json.loads(campaign.generation_metadata or "{}")
    except json.JSONDecodeError:
        return {}
    return metadata if isinstance(metadata, dict) else {}


def _mentions_record(question: str, name: str, email: str) -> bool:
    normalized_question = question.casefold()
    normalized_name = name.casefold()
    if email.casefold() in normalized_question or normalized_name in normalized_question:
        return True
    question_words = set(re.findall(r"[a-z0-9]+", normalized_question))
    name_words = [
        word
        for word in re.findall(r"[a-z0-9]+", normalized_name)
        if len(word) > 2 and word not in {"lead", "customer", "contact"}
    ]
    return any(word in question_words for word in name_words)


def build_dataset_context(
    db: Session,
    dataset_version_id: int | None,
    *,
    question: str | None = None,
) -> dict:
    context_version = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if context_version is None or context_version.dataset.is_demo:
        return {
            "status": "insufficient_data",
            "dataset_version_id": dataset_version_id,
            "summary": {
                "record_counts": {},
                "revenue_by_currency": {},
            },
            "limits": ["No ready active dataset version is available."],
            "question_matches": False if question is not None else None,
            "leads": [],
            "customers": [],
            "products": [],
            "transactions": [],
            "campaigns": [],
            "follow_ups": [],
        }

    all_leads = (
        db.query(Lead)
        .filter(
            Lead.dataset_version_id == context_version.id,
            Lead.is_training_sample.is_(False),
            Lead.is_demo.is_(False),
        )
        .order_by(Lead.id.asc())
        .all()
    )
    all_customers = (
        db.query(Customer)
        .filter(
            Customer.dataset_version_id == context_version.id,
            Customer.is_demo.is_(False),
        )
        .order_by(Customer.id.asc())
        .all()
    )
    products = (
        db.query(Product)
        .filter(
            Product.dataset_version_id == context_version.id,
            Product.is_demo.is_(False),
        )
        .order_by(Product.id.asc())
        .limit(100)
        .all()
    )
    all_transactions = (
        db.query(Transaction)
        .filter(
            Transaction.dataset_version_id == context_version.id,
            Transaction.is_demo.is_(False),
        )
        .order_by(Transaction.occurred_at.desc(), Transaction.id.desc())
        .all()
    )
    all_follow_ups = (
        db.query(FollowUp)
        .filter(
            FollowUp.dataset_version_id == context_version.id,
            FollowUp.is_demo.is_(False),
        )
        .order_by(FollowUp.due_at.desc(), FollowUp.id.desc())
        .all()
    )
    all_campaigns = (
        db.query(Campaign)
        .filter(
            Campaign.dataset_version_id == context_version.id,
            Campaign.is_demo.is_(False),
        )
        .order_by(Campaign.id.asc())
        .limit(100)
        .all()
    )
    leads = all_leads
    customers = all_customers
    if question is not None:
        normalized_question = question.casefold()
        leads = [
            lead for lead in all_leads
            if _mentions_record(question, lead.name, lead.email)
        ]
        customers = [
            customer for customer in all_customers
            if _mentions_record(question, customer.name, customer.email)
        ]
        leads.sort(key=lambda lead: (
            0 if lead.email.casefold() in normalized_question else
            1 if lead.name.casefold() in normalized_question else 2,
            lead.id,
        ))
        customers.sort(key=lambda customer: (
            0 if customer.email.casefold() in normalized_question else
            1 if customer.name.casefold() in normalized_question else 2,
            customer.id,
        ))
        leads = leads[:20]
        customers = customers[:20]
    else:
        leads = leads[:20]
        customers = customers[:20]

    lead_ids = [lead.id for lead in leads]
    customer_ids = [customer.id for customer in customers]
    transactions = []
    follow_ups = []
    campaigns = []
    customer_by_id = {customer.id: customer for customer in all_customers}
    if question is not None:
        transaction_question = any(
            word in question.casefold()
            for word in ("transaction", "order", "payment", "purchase", "revenue")
        )
        reference_matches = [
            transaction
            for transaction in all_transactions
            if transaction.reference.casefold() in question.casefold()
        ]
        if customer_ids:
            transactions = [
                transaction
                for transaction in all_transactions
                if transaction.customer_id in customer_ids
                or transaction in reference_matches
            ]
        elif reference_matches:
            transactions = reference_matches
        elif transaction_question:
            transactions = all_transactions
        follow_up_question = any(
            term in question.casefold()
            for term in ("follow up", "follow-up", "reminder")
        )
        if lead_ids or customer_ids:
            follow_ups = [
                follow_up
                for follow_up in all_follow_ups
                if follow_up.lead_id in lead_ids
                or follow_up.customer_id in customer_ids
            ]
        elif follow_up_question:
            follow_ups = all_follow_ups
        campaign_question = "campaign" in question.casefold()
        for campaign in all_campaigns:
            metadata = _campaign_metadata(campaign)
            audience_customer_ids = metadata.get("audience_customer_ids", [])
            audience_lead_ids = metadata.get("audience_lead_ids", [])
            if not isinstance(audience_customer_ids, list):
                audience_customer_ids = []
            if not isinstance(audience_lead_ids, list):
                audience_lead_ids = []
            if (
                campaign.name.casefold() in question.casefold()
                or campaign_question
                or any(record_id in customer_ids for record_id in audience_customer_ids)
                or any(record_id in lead_ids for record_id in audience_lead_ids)
            ):
                campaigns.append({
                    "id": campaign.id,
                    "name": campaign.name,
                    "objective": campaign.objective,
                    "platform": campaign.platform,
                    "status": campaign.status,
                    "audience_customers": [
                        {
                            "name": customer_by_id[record_id].name,
                            "email": customer_by_id[record_id].email,
                        }
                        for record_id in audience_customer_ids
                        if record_id in customer_by_id
                    ],
                    "audience_leads": [
                        {"name": lead.name, "email": lead.email}
                        for lead in all_leads
                        if lead.id in audience_lead_ids
                    ],
                    "performance_metrics": metadata.get("performance_metrics", {}),
                })

    lead_by_id = {lead.id: lead for lead in all_leads}
    revenue_by_currency: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"gross_sales": Decimal("0"), "refunds": Decimal("0")}
    )
    for transaction in all_transactions:
        if transaction.status == "completed":
            revenue_by_currency[transaction.currency]["gross_sales"] += transaction.amount
        elif transaction.status == "refunded":
            revenue_by_currency[transaction.currency]["refunds"] += transaction.amount
    summary = {
        "record_counts": {
            "leads": len(all_leads),
            "customers": len(all_customers),
            "transactions": len(all_transactions),
            "campaigns": len(all_campaigns),
            "follow_ups": len(all_follow_ups),
        },
        "revenue_by_currency": {
            currency: {
                "gross_sales": str(values["gross_sales"]),
                "refunds": str(values["refunds"]),
                "net_sales": str(values["gross_sales"] - values["refunds"]),
            }
            for currency, values in sorted(revenue_by_currency.items())
        },
    }
    return {
        "status": "available" if all_leads or all_customers or products else "insufficient_data",
        "dataset_version_id": context_version.id,
        "dataset_id": context_version.dataset_id,
        "summary": summary,
        "question_matches": (
            bool(leads or customers or transactions or campaigns or follow_ups)
            if question is not None
            else None
        ),
        "limits": [
            "Only records linked to the selected dataset version are included.",
            "Stored calculations and unavailable metrics must not be fabricated.",
        ],
        "leads": [
            {
                "id": lead.id,
                "name": lead.name,
                "email": lead.email,
                "status": lead.status,
                "source": lead.source,
                "engagement_score": lead.engagement_score,
            }
            for lead in leads
        ],
        "customers": [
            {
                "id": customer.id,
                "id": customer.id,
                "name": customer.name,
                "email": customer.email,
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
        "transactions": [
            {
                "reference": transaction.reference,
                "customer_id": transaction.customer_id,
                "customer_name": (
                    customer_by_id[transaction.customer_id].name
                    if transaction.customer_id in customer_by_id
                    else "unknown customer"
                ),
                "customer_email": (
                    customer_by_id[transaction.customer_id].email
                    if transaction.customer_id in customer_by_id
                    else None
                ),
                "amount": str(transaction.amount),
                "currency": transaction.currency,
                "status": transaction.status,
                "occurred_at": transaction.occurred_at.isoformat(),
                "description": transaction.description,
            }
            for transaction in transactions
        ],
        "campaigns": campaigns,
        "follow_ups": [
            {
                "id": follow_up.id,
                "lead_id": follow_up.lead_id,
                "customer_id": follow_up.customer_id,
                "contact_name": (
                    lead_by_id[follow_up.lead_id].name
                    if follow_up.lead_id in lead_by_id
                    else customer_by_id[follow_up.customer_id].name
                    if follow_up.customer_id in customer_by_id
                    else "unknown contact"
                ),
                "due_at": follow_up.due_at.isoformat(),
                "status": follow_up.status,
                "channel": follow_up.channel,
            }
            for follow_up in follow_ups
        ],
    }
