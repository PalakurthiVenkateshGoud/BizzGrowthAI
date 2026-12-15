from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.models import Campaign, Customer, FollowUp, Lead, Product, Transaction
from app.services.analytics import (
    AnalyticsDateRange,
    AnalyticsFilters,
    AnalyticsValidationError,
    analytics_snapshot,
    campaign_analytics,
    customer_analytics,
    customer_intelligence_analytics,
    followup_analytics,
    lead_analytics,
    product_analytics,
    revenue_analytics,
)


@pytest.fixture
def analytics_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'analytics.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def test_date_range_uses_inclusive_start_and_exclusive_next_day():
    date_range = AnalyticsDateRange(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        timezone_name="UTC",
    )

    start, end = date_range.utc_bounds()

    assert start == datetime(2026, 1, 1, 0, 0)
    assert end == datetime(2026, 1, 2, 0, 0)


def test_timezone_date_boundaries_are_converted_to_naive_utc():
    date_range = AnalyticsDateRange(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
        timezone_name="Asia/Kolkata",
    )

    start, end = date_range.utc_bounds()

    assert start == datetime(2025, 12, 31, 18, 30)
    assert end == datetime(2026, 1, 1, 18, 30)


def test_invalid_date_range_timezone_and_limit_are_rejected():
    with pytest.raises(AnalyticsValidationError, match="start_date"):
        AnalyticsDateRange(
            start_date=date(2026, 2, 1),
            end_date=date(2026, 1, 1),
        )

    with pytest.raises(AnalyticsValidationError, match="IANA timezone"):
        AnalyticsDateRange(timezone_name="Not/A_Timezone").utc_bounds()

    with pytest.raises(AnalyticsValidationError, match="limit"):
        AnalyticsFilters(limit=501)


def test_lead_query_excludes_training_and_demo_by_default(analytics_db):
    analytics_db.add_all([
        Lead(
            name="Real interested",
            email="real@example.com",
            source="Website",
            status="interested",
            is_demo=False,
            is_training_sample=False,
            created_at=datetime(2026, 1, 1, 10, 0),
        ),
        Lead(
            name="Demo new",
            email="demo@example.com",
            source="Instagram",
            status="new",
            is_demo=True,
            is_training_sample=False,
            created_at=datetime(2026, 1, 1, 11, 0),
        ),
        Lead(
            name="Training converted",
            email="training@example.com",
            source="Referral",
            status="converted",
            is_demo=True,
            is_training_sample=True,
            created_at=datetime(2026, 1, 1, 12, 0),
        ),
    ])
    analytics_db.commit()

    default_result = lead_analytics(analytics_db)

    assert default_result["scope"] == {"status": "ready", "total": 1}
    assert default_result["status_distribution"] == [
        {"value": "interested", "count": 1}
    ]
    assert default_result["source_distribution"] == [
        {"value": "Website", "count": 1}
    ]

    with_demo = lead_analytics(
        analytics_db,
        AnalyticsFilters(include_demo=True),
    )
    assert with_demo["scope"]["total"] == 2


def test_lead_filters_and_timezone_boundaries(analytics_db):
    analytics_db.add_all([
        Lead(
            name="Included",
            email="included@example.com",
            source="Website",
            status="converted",
            is_demo=False,
            created_at=datetime(2025, 12, 31, 18, 30),
        ),
        Lead(
            name="Excluded after end",
            email="excluded@example.com",
            source="Website",
            status="converted",
            is_demo=False,
            created_at=datetime(2026, 1, 1, 18, 30),
        ),
        Lead(
            name="Wrong source",
            email="wrong-source@example.com",
            source="Referral",
            status="converted",
            is_demo=False,
            created_at=datetime(2025, 12, 31, 19, 0),
        ),
    ])
    analytics_db.commit()

    filters = AnalyticsFilters(
        source="Website",
        status="converted",
        date_range=AnalyticsDateRange(
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 1),
            timezone_name="Asia/Kolkata",
        ),
    )
    result = lead_analytics(analytics_db, filters)

    assert result["scope"]["total"] == 1
    assert result["status_distribution"] == [
        {"value": "converted", "count": 1}
    ]
    assert result["source_distribution"] == [
        {"value": "Website", "count": 1}
    ]


def test_empty_and_insufficient_states_do_not_invent_values(analytics_db):
    snapshot = analytics_snapshot(analytics_db)

    assert snapshot["leads"]["scope"]["status"] == "insufficient_data"
    assert snapshot["customers"]["scope"]["status"] == "insufficient_data"
    assert snapshot["all_time_customers"]["status"] == "insufficient_data"
    assert snapshot["products"]["scope"]["status"] == "insufficient_data"
    assert snapshot["campaigns"]["scope"]["status"] == "insufficient_data"
    assert snapshot["follow_ups"]["scope"]["status"] == "insufficient_data"
    assert snapshot["revenue"]["scope"]["status"] == "insufficient_data"
    assert snapshot["leads"]["conversion_outcome"]["conversion_rate_percent"] is None
    assert snapshot["unavailable"]["status"] == "unavailable"


def test_revenue_uses_completed_and_refunded_persisted_transactions(analytics_db):
    customer = Customer(
        name="Synthetic customer",
        email="customer@example.test",
        is_demo=False,
    )
    analytics_db.add(customer)
    analytics_db.flush()
    analytics_db.add_all([
        Transaction(
            reference="ORDER-001",
            customer_id=customer.id,
            amount="120.00",
            currency="USD",
            status="completed",
            occurred_at=datetime(2026, 3, 10, 12, 0),
        ),
        Transaction(
            reference="ORDER-002",
            customer_id=customer.id,
            amount="20.00",
            currency="USD",
            status="refunded",
            occurred_at=datetime(2026, 3, 11, 12, 0),
        ),
        Transaction(
            reference="ORDER-003",
            customer_id=customer.id,
            amount="70.00",
            currency="USD",
            status="pending",
            occurred_at=datetime(2026, 3, 12, 12, 0),
        ),
    ])
    analytics_db.commit()

    result = revenue_analytics(
        analytics_db,
        AnalyticsFilters(
            date_range=AnalyticsDateRange(
                start_date=date(2026, 3, 10),
                end_date=date(2026, 3, 11),
            ),
        ),
    )

    assert result["scope"] == {"status": "ready", "total": 2}
    assert result["currency"] == "USD"
    assert result["gross_sales"] == 120.0
    assert result["refunds"] == 20.0
    assert result["net_sales"] == 100.0
    assert result["currency_breakdown"][0]["transaction_count"] == 2


def test_customer_segment_and_stored_value_filters(analytics_db):
    analytics_db.add_all([
        Customer(
            name="Real Engaged",
            email="real-customer@example.com",
            segment="Engaged",
            lifetime_value=1200,
            sentiment="Positive",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Customer(
            name="Demo Loyal",
            email="demo-customer@example.com",
            segment="Loyal",
            lifetime_value=900,
            is_demo=True,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
    ])
    analytics_db.commit()

    result = customer_analytics(
        analytics_db,
        AnalyticsFilters(
            segment="Engaged",
            date_range=AnalyticsDateRange(
                start_date=date(2026, 1, 2),
                end_date=date(2026, 1, 2),
            ),
        ),
    )

    assert result["scope"]["total"] == 1
    assert result["segment_distribution"] == [
        {"value": "Engaged", "count": 1}
    ]
    assert result["stored_lifetime_value"]["value"] == 1200
    assert result["stored_lifetime_value"]["currency"] == "unavailable"
    assert result["stored_sentiment_distribution"] == [
        {"value": "Positive", "count": 1}
    ]


def test_product_campaign_and_follow_up_filters(analytics_db):
    lead = Lead(
        name="Priority Lead",
        email="priority-lead@example.test",
        source="Referral",
        status="new",
        is_demo=False,
        created_at=datetime(2026, 1, 2, 8, 0),
    )
    customer = Customer(
        name="Priority Customer",
        email="priority-customer@example.test",
        is_demo=False,
    )
    analytics_db.add_all([lead, customer])
    analytics_db.flush()
    analytics_db.add_all([
        Product(
            name="Real Product",
            category="Software",
            price=999,
            in_stock=True,
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Product(
            name="Demo Product",
            category="Demo",
            price=500,
            in_stock=False,
            is_demo=True,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
        Campaign(
            name="Real Campaign",
            objective="Awareness",
            platform="Email",
            status="active",
            budget=1500,
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Campaign(
            name="Demo Campaign",
            objective="Awareness",
            platform="Instagram",
            status="draft",
            budget=100,
            is_demo=True,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
        FollowUp(
            due_at=datetime(2026, 1, 2, 9, 0),
            status="pending",
            channel="email",
            customer_id=customer.id,
            is_demo=False,
            created_at=datetime(2026, 1, 2, 8, 0),
        ),
        FollowUp(
            due_at=datetime(2026, 1, 1, 9, 0),
            status="overdue",
            channel="phone",
            lead_id=lead.id,
            is_demo=False,
            created_at=datetime(2026, 1, 1, 8, 0),
        ),
    ])
    analytics_db.commit()

    date_range = AnalyticsDateRange(
        start_date=date(2026, 1, 2),
        end_date=date(2026, 1, 2),
    )

    products = product_analytics(
        analytics_db,
        AnalyticsFilters(date_range=date_range),
    )
    campaigns = campaign_analytics(
        analytics_db,
        AnalyticsFilters(
            status="active",
            platform="Email",
            date_range=date_range,
        ),
    )
    follow_ups = followup_analytics(
        analytics_db,
        AnalyticsFilters(status="pending", date_range=date_range),
    )

    assert products["scope"]["total"] == 1
    assert products["in_stock_count"] == 1
    assert campaigns["scope"]["total"] == 1
    assert campaigns["status_distribution"] == [
        {"value": "active", "count": 1}
    ]
    assert follow_ups["scope"]["total"] == 1
    assert follow_ups["status_distribution"] == [
        {"value": "pending", "count": 1}
    ]
    assert [item["contact_name"] for item in follow_ups["priority_items"]] == [
        "Priority Lead",
        "Priority Customer",
    ]


def test_distribution_query_respects_limit(analytics_db):
    analytics_db.add_all([
        Lead(
            name=f"Lead {index}",
            email=f"lead-limit-{index}@example.com",
            source=f"Source {index}",
            status="new",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        )
        for index in range(6)
    ])
    analytics_db.commit()

    result = lead_analytics(
        analytics_db,
        AnalyticsFilters(limit=3),
    )

    assert len(result["source_distribution"]) == 3


def test_customer_intelligence_reports_available_and_unavailable_metrics(analytics_db):
    analytics_db.add_all([
        Customer(
            name="Stored Segment Customer",
            email="intelligence@example.com",
            segment="Engaged",
            lifetime_value=1200,
            sentiment="Positive",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Customer(
            name="Demo Customer",
            email="intelligence-demo@example.com",
            segment="Loyal",
            lifetime_value=900,
            sentiment="Negative",
            is_demo=True,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
    ])
    analytics_db.commit()

    result = customer_intelligence_analytics(analytics_db)

    assert result["customer"]["scope"]["status"] == "ready"
    assert result["customer"]["scope"]["total"] == 1
    assert result["customer"]["segment_distribution"] == [
        {"value": "Engaged", "count": 1}
    ]
    assert result["customer"]["stored_sentiment_distribution"] == [
        {"value": "Positive", "count": 1}
    ]
    assert result["customer"]["stored_lifetime_value"]["status"] == "stored_value"
    assert result["availability"]["stored_segment_distribution"]["status"] == "available"
    assert result["availability"]["stored_sentiment_distribution"]["status"] == "available"
    assert result["availability"]["repeat_purchase"]["status"] == "unavailable"
    assert result["availability"]["customer_activity"]["status"] == "unavailable"
    assert result["availability"]["retention"]["status"] == "unavailable"
    assert result["availability"]["churn"]["status"] == "unavailable"
    assert result["availability"]["verified_lifetime_value"]["status"] == "unavailable"
    assert result["availability"]["customer_engagement"]["status"] == "unavailable"
    assert result["availability"]["measured_sentiment"]["status"] == "unavailable"


def test_conversion_outcome_formula_and_reconciliation(analytics_db):
    analytics_db.add_all([
        Lead(
            name="Converted",
            email="converted-reconcile@example.com",
            source="Website",
            status="converted",
            is_demo=False,
            is_training_sample=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Lead(
            name="Lost",
            email="lost-reconcile@example.com",
            source="Referral",
            status="lost",
            is_demo=False,
            is_training_sample=False,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
        Lead(
            name="Open",
            email="open-reconcile@example.com",
            source="Website",
            status="new",
            is_demo=False,
            is_training_sample=False,
            created_at=datetime(2026, 1, 2, 11, 0),
        ),
        Lead(
            name="Training",
            email="training-reconcile@example.com",
            source="Website",
            status="converted",
            is_demo=True,
            is_training_sample=True,
            created_at=datetime(2026, 1, 2, 12, 0),
        ),
    ])
    analytics_db.commit()

    result = lead_analytics(analytics_db)

    assert result["conversion_outcome"] == {
        "converted": 1,
        "lost": 1,
        "denominator": 2,
        "conversion_rate_percent": 50.0,
        "status": "ready",
    }
    assert result["scope"]["total"] == 3


def test_source_filter_applies_to_conversion_outcome(analytics_db):
    analytics_db.add_all([
        Lead(
            name="Website Converted",
            email="website-converted@example.com",
            source="Website",
            status="converted",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Lead(
            name="Referral Lost",
            email="referral-lost@example.com",
            source="Referral",
            status="lost",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
    ])
    analytics_db.commit()

    result = lead_analytics(
        analytics_db,
        AnalyticsFilters(source="Website"),
    )

    assert result["scope"]["total"] == 1
    assert result["conversion_outcome"]["converted"] == 1
    assert result["conversion_outcome"]["lost"] == 0
    assert result["conversion_outcome"]["conversion_rate_percent"] == 100.0


def test_filter_with_no_matching_real_records_returns_empty(analytics_db):
    analytics_db.add_all([
        Customer(
            name="Real Customer",
            email="existing-customer@example.com",
            segment="Engaged",
            lifetime_value=100,
            is_demo=False,
        ),
    ])
    analytics_db.commit()

    no_match = customer_analytics(
        analytics_db,
        AnalyticsFilters(segment="Loyal"),
    )

    assert no_match["scope"]["status"] == "empty"
    assert no_match["scope"]["total"] == 0


def test_customer_segment_sentiment_and_lifetime_metadata_are_isolated_from_demo(
    analytics_db,
):
    analytics_db.add_all([
        Customer(
            name="Real Engaged",
            email="real-engaged@example.com",
            segment="Engaged",
            lifetime_value=1200,
            sentiment="Positive",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 9, 0),
        ),
        Customer(
            name="Real Loyal",
            email="real-loyal@example.com",
            segment="Loyal",
            lifetime_value=300,
            sentiment="Negative",
            is_demo=False,
            created_at=datetime(2026, 1, 2, 10, 0),
        ),
        Customer(
            name="Demo Engaged",
            email="demo-engaged@example.com",
            segment="Engaged",
            lifetime_value=999999,
            sentiment="Negative",
            is_demo=True,
            created_at=datetime(2026, 1, 2, 11, 0),
        ),
    ])
    analytics_db.commit()

    result = customer_intelligence_analytics(
        analytics_db,
        AnalyticsFilters(limit=1),
    )

    assert result["customer"]["scope"]["total"] == 2
    assert result["customer"]["stored_lifetime_value"]["value"] == 1500
    assert result["customer"]["stored_lifetime_value"]["caveat"] == (
        "Not evidence of realized revenue or sales."
    )
    assert len(result["customer"]["segment_distribution"]) == 1
    assert len(result["customer"]["stored_sentiment_distribution"]) == 1
    assert sum(
        item["count"]
        for item in result["customer"]["stored_sentiment_distribution"]
    ) <= 1


def test_customer_intelligence_context_never_contains_identity_fields(analytics_db):
    analytics_db.add(Customer(
        name="Private Customer",
        email="private@example.com",
        phone="9876543210",
        segment="Engaged",
        lifetime_value=1200,
        sentiment="Positive",
        is_demo=False,
        created_at=datetime(2026, 1, 2, 9, 0),
    ))
    analytics_db.commit()

    result = customer_intelligence_analytics(analytics_db)

    serialized = repr(result)
    assert "Private Customer" not in serialized
    assert "private@example.com" not in serialized
    assert "9876543210" not in serialized
    assert "Engaged" in serialized
    assert "stored_value" in serialized
