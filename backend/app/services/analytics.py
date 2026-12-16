from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import (
    Campaign,
    BusinessDataset,
    Customer,
    DatasetVersion,
    FollowUp,
    Lead,
    Product,
    Transaction,
)

MAX_ANALYTICS_LIMIT = 500
DEFAULT_ANALYTICS_LIMIT = 100
DEFAULT_ANALYTICS_TIMEZONE = "UTC"
FALLBACK_REPORT_TIMEZONES = {
    "UTC": timezone.utc,
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30)),
}


class AnalyticsValidationError(ValueError):
    pass


@dataclass(frozen=True)
class AnalyticsDateRange:
    start_date: date | None = None
    end_date: date | None = None
    timezone_name: str = DEFAULT_ANALYTICS_TIMEZONE

    def __post_init__(self) -> None:
        if self.start_date is not None and self.end_date is not None:
            if self.start_date > self.end_date:
                raise AnalyticsValidationError(
                    "start_date must be on or before end_date"
                )

    def utc_bounds(self) -> tuple[datetime | None, datetime | None]:
        try:
            report_zone = ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            report_zone = FALLBACK_REPORT_TIMEZONES.get(self.timezone_name)
            if report_zone is None:
                raise AnalyticsValidationError(
                    "timezone_name must be a valid IANA timezone"
                ) from exc

        start = None
        if self.start_date is not None:
            local_start = datetime.combine(
                self.start_date,
                time.min,
                tzinfo=report_zone,
            )
            start = local_start.astimezone(timezone.utc).replace(tzinfo=None)

        end = None
        if self.end_date is not None:
            local_end_exclusive = datetime.combine(
                self.end_date + timedelta(days=1),
                time.min,
                tzinfo=report_zone,
            )
            end = local_end_exclusive.astimezone(timezone.utc).replace(tzinfo=None)

        return start, end


@dataclass(frozen=True)
class AnalyticsFilters:
    include_demo: bool = False
    dataset_version_id: int | None = None
    status: str | None = None
    source: str | None = None
    segment: str | None = None
    platform: str | None = None
    limit: int = DEFAULT_ANALYTICS_LIMIT
    date_range: AnalyticsDateRange = AnalyticsDateRange()

    def __post_init__(self) -> None:
        if isinstance(self.limit, bool) or not isinstance(self.limit, int):
            raise AnalyticsValidationError("limit must be an integer")
        if self.limit < 1 or self.limit > MAX_ANALYTICS_LIMIT:
            raise AnalyticsValidationError(
                f"limit must be between 1 and {MAX_ANALYTICS_LIMIT}"
            )


def _apply_range(query, column, date_range: AnalyticsDateRange):
    start, end = date_range.utc_bounds()
    if start is not None:
        query = query.filter(column >= start)
    if end is not None:
        query = query.filter(column < end)
    return query


def _apply_dataset_scope(query, model, dataset_version_id: int | None):
    if dataset_version_id is not None and hasattr(model, "dataset_version_id"):
        query = query.filter(model.dataset_version_id == dataset_version_id)
    if hasattr(model, "dataset_version_id"):
        demo_dataset = (
            select(DatasetVersion.id)
            .join(BusinessDataset, BusinessDataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == model.dataset_version_id,
                BusinessDataset.is_demo.is_(True),
            )
            .exists()
        )
        query = query.filter(~demo_dataset)
    return query


def _count_state(
    total: int,
    real_total: int,
    global_real_total: int | None = None,
) -> dict[str, object]:
    if global_real_total == 0:
        return {"status": "insufficient_data", "total": total}
    if real_total == 0 or total == 0:
        return {"status": "empty", "total": 0}
    return {"status": "ready", "total": total}


def lead_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    global_real_total = int(
        _apply_dataset_scope(
            db.query(func.count(Lead.id)),
            Lead,
            filters.dataset_version_id,
        )
        .filter(
            Lead.is_training_sample.is_(False),
            Lead.is_demo.is_(False),
        )
        .scalar()
        or 0
    )

    real_query = _apply_dataset_scope(
        db.query(func.count(Lead.id)),
        Lead,
        filters.dataset_version_id,
    ).filter(
        Lead.is_training_sample.is_(False),
        Lead.is_demo.is_(False),
    )
    if filters.status:
        real_query = real_query.filter(Lead.status == filters.status)
    if filters.source:
        real_query = real_query.filter(Lead.source == filters.source)
    real_query = _apply_range(real_query, Lead.created_at, filters.date_range)
    real_total = int(real_query.scalar() or 0)

    query = _apply_dataset_scope(
        db.query(Lead),
        Lead,
        filters.dataset_version_id,
    ).filter(Lead.is_training_sample.is_(False))
    if not filters.include_demo:
        query = query.filter(Lead.is_demo.is_(False))
    if filters.status:
        query = query.filter(Lead.status == filters.status)
    if filters.source:
        query = query.filter(Lead.source == filters.source)
    query = _apply_range(query, Lead.created_at, filters.date_range)

    total = int(query.count())

    status_rows = _apply_dataset_scope(
        db.query(Lead.status, func.count(Lead.id)),
        Lead,
        filters.dataset_version_id,
    )
    status_rows = (
        status_rows
        .filter(Lead.is_training_sample.is_(False))
        .filter(Lead.is_demo.is_(False) if not filters.include_demo else True)
        .filter(Lead.status == filters.status if filters.status else True)
        .filter(Lead.source == filters.source if filters.source else True)
    )
    status_rows = _apply_range(status_rows, Lead.created_at, filters.date_range)
    status_distribution = [
        {"value": value, "count": int(count)}
        for value, count in (
            status_rows.group_by(Lead.status)
            .order_by(func.count(Lead.id).desc(), Lead.status.asc())
            .limit(filters.limit)
            .all()
        )
    ]

    source_rows = _apply_dataset_scope(
        db.query(Lead.source, func.count(Lead.id)),
        Lead,
        filters.dataset_version_id,
    )
    source_rows = (
        source_rows
        .filter(Lead.is_training_sample.is_(False))
        .filter(Lead.is_demo.is_(False) if not filters.include_demo else True)
        .filter(Lead.status == filters.status if filters.status else True)
        .filter(Lead.source == filters.source if filters.source else True)
    )
    source_rows = _apply_range(source_rows, Lead.created_at, filters.date_range)
    source_distribution = [
        {"value": value, "count": int(count)}
        for value, count in (
            source_rows.group_by(Lead.source)
            .order_by(func.count(Lead.id).desc(), Lead.source.asc())
            .limit(filters.limit)
            .all()
        )
    ]

    outcome_query = _apply_dataset_scope(
        db.query(
            func.sum(case((Lead.status == "converted", 1), else_=0)),
            func.sum(case((Lead.status == "lost", 1), else_=0)),
        ),
        Lead,
        filters.dataset_version_id,
    )
    outcome_query = (
        outcome_query
        .filter(Lead.is_training_sample.is_(False))
        .filter(Lead.is_demo.is_(False) if not filters.include_demo else True)
        .filter(Lead.status.in_(("converted", "lost")))
    )
    if filters.status:
        outcome_query = outcome_query.filter(Lead.status == filters.status)
    if filters.source:
        outcome_query = outcome_query.filter(Lead.source == filters.source)
    outcome_query = _apply_range(outcome_query, Lead.created_at, filters.date_range)
    converted, lost = outcome_query.one()
    converted = int(converted or 0)
    lost = int(lost or 0)
    outcome_denominator = converted + lost
    conversion_rate = (
        round(converted * 100.0 / outcome_denominator, 4)
        if outcome_denominator
        else None
    )

    state = _count_state(total, real_total, global_real_total)
    return {
        "scope": state,
        "status_distribution": status_distribution,
        "source_distribution": source_distribution,
        "conversion_outcome": {
            "converted": converted,
            "lost": lost,
            "denominator": outcome_denominator,
            "conversion_rate_percent": conversion_rate,
            "status": "ready" if outcome_denominator else "insufficient_data",
        },
        "predicted_conversion": {
            "status": "insufficient_data",
            "message": "Model provenance is process-local and not persisted.",
        },
    }


def customer_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    global_real_total = int(
        _apply_dataset_scope(db.query(func.count(Customer.id)), Customer, filters.dataset_version_id)
        .filter(Customer.is_demo.is_(False))
        .scalar()
        or 0
    )

    real_query = _apply_dataset_scope(
        db.query(func.count(Customer.id)),
        Customer,
        filters.dataset_version_id,
    ).filter(
        Customer.is_demo.is_(False)
    )
    if filters.segment:
        real_query = real_query.filter(Customer.segment == filters.segment)
    real_query = _apply_range(real_query, Customer.created_at, filters.date_range)
    real_total = int(real_query.scalar() or 0)

    query = _apply_dataset_scope(db.query(Customer), Customer, filters.dataset_version_id)
    if not filters.include_demo:
        query = query.filter(Customer.is_demo.is_(False))
    if filters.segment:
        query = query.filter(Customer.segment == filters.segment)
    query = _apply_range(query, Customer.created_at, filters.date_range)
    total = int(query.count())

    segment_rows = _apply_dataset_scope(
        db.query(Customer.segment, func.count(Customer.id)),
        Customer,
        filters.dataset_version_id,
    )
    segment_rows = (
        segment_rows
        .filter(Customer.is_demo.is_(False) if not filters.include_demo else True)
        .filter(Customer.segment == filters.segment if filters.segment else True)
    )
    segment_rows = _apply_range(
        segment_rows,
        Customer.created_at,
        filters.date_range,
    )
    segment_distribution = [
        {"value": value, "count": int(count)}
        for value, count in (
            segment_rows.group_by(Customer.segment)
            .order_by(func.count(Customer.id).desc(), Customer.segment.asc())
            .limit(filters.limit)
            .all()
        )
    ]

    lifetime_query = _apply_dataset_scope(
        db.query(func.sum(Customer.lifetime_value)),
        Customer,
        filters.dataset_version_id,
    )
    if not filters.include_demo:
        lifetime_query = lifetime_query.filter(Customer.is_demo.is_(False))
    if filters.segment:
        lifetime_query = lifetime_query.filter(Customer.segment == filters.segment)
    lifetime_query = _apply_range(
        lifetime_query,
        Customer.created_at,
        filters.date_range,
    )
    stored_lifetime_value = lifetime_query.scalar()

    sentiment_rows = _apply_dataset_scope(
        db.query(Customer.sentiment, func.count(Customer.id)),
        Customer,
        filters.dataset_version_id,
    )
    sentiment_rows = (
        sentiment_rows
        .filter(Customer.is_demo.is_(False) if not filters.include_demo else True)
    )
    sentiment_rows = _apply_range(
        sentiment_rows,
        Customer.created_at,
        filters.date_range,
    )
    if filters.segment:
        sentiment_rows = sentiment_rows.filter(Customer.segment == filters.segment)
    stored_sentiment_distribution = [
        {"value": value, "count": int(count)}
        for value, count in (
            sentiment_rows.group_by(Customer.sentiment)
            .order_by(func.count(Customer.id).desc(), Customer.sentiment.asc())
            .limit(filters.limit)
            .all()
        )
    ]

    return {
        "scope": _count_state(total, real_total, global_real_total),
        "segment_distribution": segment_distribution,
        "stored_sentiment_distribution": stored_sentiment_distribution,
        "stored_lifetime_value": {
            "status": "insufficient_data" if real_total == 0 else "stored_value",
            "value": float(stored_lifetime_value) if stored_lifetime_value is not None else None,
            "currency": "unavailable",
            "caveat": "Not evidence of realized revenue or sales.",
        },
    }


def product_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    global_real_total = int(
        _apply_dataset_scope(db.query(func.count(Product.id)), Product, filters.dataset_version_id)
        .filter(Product.is_demo.is_(False))
        .scalar()
        or 0
    )

    real_query = _apply_dataset_scope(
        db.query(func.count(Product.id)),
        Product,
        filters.dataset_version_id,
    ).filter(
        Product.is_demo.is_(False)
    )
    real_query = _apply_range(real_query, Product.created_at, filters.date_range)
    real_total = int(real_query.scalar() or 0)

    query = _apply_dataset_scope(db.query(Product), Product, filters.dataset_version_id)
    if not filters.include_demo:
        query = query.filter(Product.is_demo.is_(False))
    query = _apply_range(query, Product.created_at, filters.date_range)
    total = int(query.count())

    stock_query = _apply_dataset_scope(
        db.query(func.sum(case((Product.in_stock.is_(True), 1), else_=0))),
        Product,
        filters.dataset_version_id,
    )
    if not filters.include_demo:
        stock_query = stock_query.filter(Product.is_demo.is_(False))
    stock_query = _apply_range(
        stock_query,
        Product.created_at,
        filters.date_range,
    )
    in_stock_count = int(stock_query.scalar() or 0)

    catalog_query = _apply_dataset_scope(
        db.query(func.sum(Product.price)),
        Product,
        filters.dataset_version_id,
    )
    if not filters.include_demo:
        catalog_query = catalog_query.filter(Product.is_demo.is_(False))
    catalog_query = _apply_range(
        catalog_query,
        Product.created_at,
        filters.date_range,
    )
    catalog_price_sum = catalog_query.scalar()

    return {
        "scope": _count_state(total, real_total, global_real_total),
        "in_stock_count": in_stock_count,
        "catalog_price_sum": {
            "status": "insufficient_data" if real_total == 0 else "catalog_value",
            "value": float(catalog_price_sum) if catalog_price_sum is not None else None,
            "currency": "unavailable",
            "caveat": "Catalog price sum is not revenue or sales.",
        },
    }


def campaign_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    global_real_total = int(
        _apply_dataset_scope(db.query(func.count(Campaign.id)), Campaign, filters.dataset_version_id)
        .filter(Campaign.is_demo.is_(False))
        .scalar()
        or 0
    )

    real_query = _apply_dataset_scope(
        db.query(func.count(Campaign.id)),
        Campaign,
        filters.dataset_version_id,
    ).filter(
        Campaign.is_demo.is_(False)
    )
    if filters.status:
        real_query = real_query.filter(Campaign.status == filters.status)
    if filters.platform:
        real_query = real_query.filter(Campaign.platform == filters.platform)
    real_query = _apply_range(real_query, Campaign.created_at, filters.date_range)
    real_total = int(real_query.scalar() or 0)

    query = _apply_dataset_scope(db.query(Campaign), Campaign, filters.dataset_version_id)
    if not filters.include_demo:
        query = query.filter(Campaign.is_demo.is_(False))
    if filters.status:
        query = query.filter(Campaign.status == filters.status)
    if filters.platform:
        query = query.filter(Campaign.platform == filters.platform)
    query = _apply_range(query, Campaign.created_at, filters.date_range)
    total = int(query.count())

    status_rows = _apply_dataset_scope(
        db.query(Campaign.status, func.count(Campaign.id)),
        Campaign,
        filters.dataset_version_id,
    )
    status_rows = (
        status_rows
        .filter(Campaign.is_demo.is_(False) if not filters.include_demo else True)
        .filter(Campaign.status == filters.status if filters.status else True)
        .filter(Campaign.platform == filters.platform if filters.platform else True)
    )
    status_rows = _apply_range(
        status_rows,
        Campaign.created_at,
        filters.date_range,
    )
    status_distribution = [
        {"value": value, "count": int(count)}
        for value, count in (
            status_rows.group_by(Campaign.status)
            .order_by(func.count(Campaign.id).desc(), Campaign.status.asc())
            .limit(filters.limit)
            .all()
        )
    ]

    budget_query = _apply_dataset_scope(
        db.query(func.sum(Campaign.budget)),
        Campaign,
        filters.dataset_version_id,
    )
    if not filters.include_demo:
        budget_query = budget_query.filter(Campaign.is_demo.is_(False))
    if filters.status:
        budget_query = budget_query.filter(Campaign.status == filters.status)
    if filters.platform:
        budget_query = budget_query.filter(Campaign.platform == filters.platform)
    budget_query = _apply_range(
        budget_query,
        Campaign.created_at,
        filters.date_range,
    )
    planned_budget = budget_query.scalar()

    return {
        "scope": _count_state(total, real_total, global_real_total),
        "status_distribution": status_distribution,
        "planned_budget": {
            "status": "insufficient_data" if real_total == 0 else "planned_value",
            "value": float(planned_budget) if planned_budget is not None else None,
            "currency": "unavailable",
            "caveat": "Planned budget is not spend or revenue.",
        },
    }


def followup_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    global_real_total = int(
        _apply_dataset_scope(db.query(func.count(FollowUp.id)), FollowUp, filters.dataset_version_id)
        .filter(FollowUp.is_demo.is_(False))
        .scalar()
        or 0
    )

    real_query = _apply_dataset_scope(
        db.query(func.count(FollowUp.id)),
        FollowUp,
        filters.dataset_version_id,
    ).filter(
        FollowUp.is_demo.is_(False)
    )
    if filters.status:
        real_query = real_query.filter(FollowUp.status == filters.status)
    real_query = _apply_range(real_query, FollowUp.due_at, filters.date_range)
    real_total = int(real_query.scalar() or 0)

    query = _apply_dataset_scope(db.query(FollowUp), FollowUp, filters.dataset_version_id)
    if not filters.include_demo:
        query = query.filter(FollowUp.is_demo.is_(False))
    if filters.status:
        query = query.filter(FollowUp.status == filters.status)
    query = _apply_range(query, FollowUp.due_at, filters.date_range)
    total = int(query.count())

    status_rows = _apply_dataset_scope(
        db.query(FollowUp.status, func.count(FollowUp.id)),
        FollowUp,
        filters.dataset_version_id,
    )
    status_rows = (
        status_rows
        .filter(FollowUp.is_demo.is_(False) if not filters.include_demo else True)
        .filter(FollowUp.status == filters.status if filters.status else True)
    )
    status_rows = _apply_range(
        status_rows,
        FollowUp.due_at,
        filters.date_range,
    )
    status_distribution = [
        {"value": value, "count": int(count)}
        for value, count in (
            status_rows.group_by(FollowUp.status)
            .order_by(func.count(FollowUp.id).desc(), FollowUp.status.asc())
            .limit(filters.limit)
            .all()
        )
    ]

    priority_query = db.query(FollowUp)
    priority_query = _apply_dataset_scope(
        priority_query,
        FollowUp,
        filters.dataset_version_id,
    )
    priority_query = priority_query.filter(
        FollowUp.status.in_(("pending", "overdue"))
    )
    if not filters.include_demo:
        priority_query = priority_query.filter(FollowUp.is_demo.is_(False))
    priority_rows = (
        priority_query
        .order_by(
            case((FollowUp.status == "overdue", 0), else_=1),
            case(
                (FollowUp.priority == "urgent", 0),
                (FollowUp.priority == "high", 1),
                (FollowUp.priority == "normal", 2),
                (FollowUp.priority == "medium", 2),
                else_=3,
            ),
            FollowUp.due_at.asc(),
            FollowUp.id.asc(),
        )
        .limit(min(filters.limit, 5))
        .all()
    )
    lead_ids = {row.lead_id for row in priority_rows if row.lead_id is not None}
    customer_ids = {row.customer_id for row in priority_rows if row.customer_id is not None}
    lead_contact_query = _apply_dataset_scope(
        db.query(Lead),
        Lead,
        filters.dataset_version_id,
    )
    customer_contact_query = _apply_dataset_scope(
        db.query(Customer),
        Customer,
        filters.dataset_version_id,
    )
    lead_contacts = {
        record.id: (record.name, record.email)
        for record in lead_contact_query
        .filter(Lead.id.in_(lead_ids))
        .all()
    } if lead_ids else {}
    customer_contacts = {
        record.id: (record.name, record.email)
        for record in customer_contact_query
        .filter(Customer.id.in_(customer_ids))
        .all()
    } if customer_ids else {}

    return {
        "scope": _count_state(total, real_total, global_real_total),
        "status_distribution": status_distribution,
        "priority_items": [
            {
                "id": row.id,
                "lead_id": row.lead_id,
                "customer_id": row.customer_id,
                "due_at": row.due_at,
                "status": row.status,
                "priority": row.priority,
                "channel": row.channel,
                "contact_name": (
                    lead_contacts.get(row.lead_id, (None, None))[0]
                    if row.lead_id is not None
                    else customer_contacts.get(row.customer_id, (None, None))[0]
                ) or "Unlinked contact",
                "contact_email": (
                    lead_contacts.get(row.lead_id, (None, None))[1]
                    if row.lead_id is not None
                    else customer_contacts.get(row.customer_id, (None, None))[1]
                ),
            }
            for row in priority_rows
        ],
    }


def revenue_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    global_real_total = int(
        _apply_dataset_scope(
            db.query(func.count(Transaction.id)),
            Transaction,
            filters.dataset_version_id,
        )
        .filter(
            Transaction.is_demo.is_(False),
        )
        .scalar()
        or 0
    )

    base_query = _apply_dataset_scope(
        db.query(Transaction),
        Transaction,
        filters.dataset_version_id,
    )
    if not filters.include_demo:
        base_query = base_query.filter(Transaction.is_demo.is_(False))
    base_query = _apply_range(base_query, Transaction.occurred_at, filters.date_range)
    total = int(base_query.count())

    real_query = _apply_dataset_scope(
        db.query(func.count(Transaction.id)),
        Transaction,
        filters.dataset_version_id,
    ).filter(
        Transaction.is_demo.is_(False),
    )
    real_query = _apply_range(real_query, Transaction.occurred_at, filters.date_range)
    real_total = int(real_query.scalar() or 0)

    completed_amount = func.sum(
        case((Transaction.status == "completed", Transaction.amount), else_=0)
    )
    refund_amount = func.sum(
        case((Transaction.status == "refunded", Transaction.amount), else_=0)
    )
    currency_rows = (
        base_query.with_entities(
            Transaction.currency,
            completed_amount,
            refund_amount,
            func.count(Transaction.id),
        )
        .filter(Transaction.status.in_(("completed", "refunded")))
        .group_by(Transaction.currency)
        .order_by(Transaction.currency.asc())
        .all()
    )
    breakdown = [
        {
            "currency": currency,
            "gross_sales": float(gross or 0),
            "refunds": float(refunds or 0),
            "net_sales": float((gross or 0) - (refunds or 0)),
            "transaction_count": int(count),
        }
        for currency, gross, refunds, count in currency_rows
    ]
    currency = breakdown[0]["currency"] if len(breakdown) == 1 else None
    return {
        "scope": _count_state(total, real_total, global_real_total),
        "currency": currency,
        "gross_sales": breakdown[0]["gross_sales"] if currency else None,
        "refunds": breakdown[0]["refunds"] if currency else None,
        "net_sales": breakdown[0]["net_sales"] if currency else None,
        "currency_breakdown": breakdown,
    }


def unavailable_analytics() -> dict[str, object]:
    return {
        "status": "unavailable",
        "reason": "Some commerce metrics need additional source-backed records or definitions.",
        "metrics": [
            "units_sold",
            "product_sales",
            "average_order_value",
            "repeat_purchase",
            "customer_revenue",
        ],
    }


def customer_intelligence_analytics(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    customer = customer_analytics(db, filters)
    return {
        "timezone": filters.date_range.timezone_name,
        "date_inclusivity": "[start_date, end_date)",
        "customer": customer,
        "availability": {
            "customer_count": customer["scope"],
            "stored_segment_distribution": {
                "status": "available",
                "caveat": "Stored segment labels only; no segment rule or rule provenance is available.",
                "source": ["customers.id", "customers.segment", "customers.is_demo", "customers.created_at"],
            },
            "stored_lifetime_value": customer["stored_lifetime_value"],
            "stored_sentiment_distribution": {
                "status": "available",
                "caveat": "Stored sentiment labels only; no measured-sentiment provenance is available.",
                "source": ["customers.id", "customers.sentiment", "customers.is_demo", "customers.created_at"],
            },
            "repeat_purchase": {
                "status": "unavailable",
                "reason": "No transaction/purchase source or approved repeat-purchase formula exists.",
                "source": ["transactions", "transaction line items", "customer linkage"],
            },
            "customer_activity": {
                "status": "unavailable",
                "reason": "No customer activity/event source or approved activity window exists.",
                "source": ["customer activity events", "customer_id", "event timestamp", "event type"],
            },
            "retention": {
                "status": "unavailable",
                "reason": "No source-backed cohort and qualifying return/activity event history exists.",
                "source": ["approved cohort", "purchase or activity events", "observation window"],
            },
            "churn": {
                "status": "unavailable",
                "reason": "No approved inactivity proxy or source-backed cohort/event history exists.",
                "source": ["approved cohort", "purchase or activity events", "inactivity window"],
            },
            "verified_lifetime_value": {
                "status": "unavailable",
                "reason": "Stored lifetime_value is not source-backed revenue or a verified CLV calculation.",
                "source": ["transactions", "customer linkage", "currency", "refund/reversal", "observation window"],
            },
            "customer_engagement": {
                "status": "unavailable",
                "reason": "No approved source-linked engagement event taxonomy or formula exists.",
                "source": ["customer activity events", "event timestamps", "event types"],
            },
            "measured_sentiment": {
                "status": "unavailable",
                "reason": "Stored sentiment labels have no survey/text/evaluator/score provenance.",
                "source": ["feedback or survey source", "sentiment score", "evaluator", "event timestamp"],
            },
        },
    }


def analytics_snapshot(
    db: Session,
    filters: AnalyticsFilters | None = None,
) -> dict[str, object]:
    filters = filters or AnalyticsFilters()
    all_time_customer_filters = replace(
        filters,
        date_range=AnalyticsDateRange(
            timezone_name=filters.date_range.timezone_name,
        ),
    )
    return {
        "timezone": filters.date_range.timezone_name,
        "date_inclusivity": "[start_date, end_date)",
        "filters": {
            "include_demo": filters.include_demo,
            "dataset_version_id": filters.dataset_version_id,
            "status": filters.status,
            "source": filters.source,
            "segment": filters.segment,
            "platform": filters.platform,
            "limit": filters.limit,
        },
        "leads": lead_analytics(db, filters),
        "customers": customer_analytics(db, filters),
        "all_time_customers": customer_analytics(
            db,
            all_time_customer_filters,
        )["scope"],
        "products": product_analytics(db, filters),
        "revenue": revenue_analytics(db, filters),
        "campaigns": campaign_analytics(db, filters),
        "follow_ups": followup_analytics(db, filters),
        "unavailable": unavailable_analytics(),
    }
