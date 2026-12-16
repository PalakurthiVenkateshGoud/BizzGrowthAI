from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base, get_db
from app.main import app
from app.models import Campaign, Customer, FollowUp, Lead, Product
from conftest import owned_test_session


@pytest.fixture
def analytics_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'analytics-api.db'}")
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with owned_test_session(engine) as db:
        db.add_all([
            Lead(
                name="Real Lead",
                email="real-api@example.com",
                source="Website",
                status="converted",
                is_demo=False,
                is_training_sample=False,
                created_at=datetime(2025, 12, 31, 18, 30),
            ),
            Lead(
                name="Demo Lead",
                email="demo-api@example.com",
                source="Instagram",
                status="new",
                is_demo=True,
                is_training_sample=False,
                created_at=datetime(2025, 12, 31, 19, 0),
            ),
            Lead(
                name="Training Lead",
                email="training-api@example.com",
                source="Referral",
                status="lost",
                is_demo=True,
                is_training_sample=True,
                created_at=datetime(2025, 12, 31, 19, 30),
            ),
            Customer(
                name="Real Customer",
                email="real-customer-api@example.com",
                segment="Engaged",
                lifetime_value=1200,
                is_demo=False,
                created_at=datetime(2025, 12, 31, 18, 30),
            ),
            Product(
                name="Real Product",
                category="Software",
                price=999,
                in_stock=True,
                is_demo=False,
                created_at=datetime(2025, 12, 31, 18, 30),
            ),
            Campaign(
                name="Real Campaign",
                objective="Awareness",
                platform="Email",
                status="active",
                budget=1500,
                is_demo=False,
                created_at=datetime(2025, 12, 31, 18, 30),
            ),
            FollowUp(
                due_at=datetime(2026, 1, 1, 9, 0),
                status="pending",
                priority="medium",
                channel="email",
                is_demo=False,
                created_at=datetime(2025, 12, 31, 18, 30),
            ),
        ])
        db.commit()

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def empty_analytics_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'analytics-api-empty.db'}")
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


def test_analytics_snapshot_valid_request(analytics_client):
    response = analytics_client.get("/api/analytics", params={
        "start_date": "2026-01-01",
        "end_date": "2026-01-01",
        "timezone": "Asia/Kolkata",
        "include_demo": "false",
        "limit": "100",
    })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["timezone"] == "Asia/Kolkata"
    assert body["date_inclusivity"] == "[start_date, end_date)"
    assert body["filters"]["include_demo"] is False
    assert body["leads"]["scope"]["status"] == "ready"
    assert body["leads"]["scope"]["total"] == 1
    assert body["unavailable"]["status"] == "unavailable"


def test_analytics_domain_endpoints_apply_filters(analytics_client):
    leads = analytics_client.get("/api/analytics/leads", params={
        "status": "converted",
        "source": "Website",
        "include_demo": "false",
    })
    customers = analytics_client.get("/api/analytics/customers", params={
        "segment": "Engaged",
    })
    products = analytics_client.get("/api/analytics/products")
    campaigns = analytics_client.get("/api/analytics/campaigns", params={
        "status": "active",
        "platform": "Email",
    })
    follow_ups = analytics_client.get("/api/analytics/follow-ups", params={
        "status": "pending",
    })

    assert leads.status_code == 200
    assert leads.json()["scope"]["total"] == 1
    assert leads.json()["status_distribution"] == [
        {"value": "converted", "count": 1}
    ]
    assert customers.status_code == 200
    assert customers.json()["scope"]["total"] == 1
    assert products.status_code == 200
    assert products.json()["scope"]["total"] == 1
    assert campaigns.status_code == 200
    assert campaigns.json()["scope"]["total"] == 1
    assert follow_ups.status_code == 200
    assert follow_ups.json()["scope"]["total"] == 1
    assert follow_ups.json()["priority_items"][0]["priority"] == "medium"


def test_customer_intelligence_endpoint_is_read_only_and_preserves_unavailable_metrics(analytics_client):
    response = analytics_client.get("/api/analytics/customers/intelligence", params={
        "segment": "Engaged",
        "include_demo": "false",
    })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["timezone"] == "UTC"
    assert body["customer"]["scope"]["total"] == 1
    assert body["customer"]["segment_distribution"] == [
        {"value": "Engaged", "count": 1}
    ]
    assert body["customer"]["stored_lifetime_value"]["status"] == "stored_value"
    assert body["availability"]["repeat_purchase"]["status"] == "unavailable"
    assert body["availability"]["retention"]["status"] == "unavailable"
    assert body["availability"]["churn"]["status"] == "unavailable"
    assert body["availability"]["verified_lifetime_value"]["status"] == "unavailable"
    assert body["availability"]["measured_sentiment"]["status"] == "unavailable"

    mutation = analytics_client.post("/api/analytics/customers/intelligence")
    assert mutation.status_code == 405


def test_demo_records_are_excluded_by_default_and_can_be_included(analytics_client):
    default_response = analytics_client.get("/api/analytics/leads")
    included_response = analytics_client.get("/api/analytics/leads", params={
        "include_demo": "true",
    })

    assert default_response.status_code == 200
    assert default_response.json()["scope"]["total"] == 1
    assert included_response.status_code == 200
    assert included_response.json()["scope"]["total"] == 2
    assert all(
        item["value"] != "lost"
        for item in included_response.json()["status_distribution"]
        if item["count"]
    )


def test_invalid_date_parameters_timezone_filters_and_limit(analytics_client):
    invalid_range = analytics_client.get("/api/analytics", params={
        "start_date": "2026-02-01",
        "end_date": "2026-01-01",
    })
    invalid_timezone = analytics_client.get("/api/analytics", params={
        "timezone": "Not/A_Timezone",
    })
    invalid_limit = analytics_client.get("/api/analytics/leads", params={
        "limit": "501",
    })

    assert invalid_range.status_code == 422
    assert "start_date" in invalid_range.text
    assert invalid_timezone.status_code == 422
    assert "timezone" in invalid_timezone.text
    assert invalid_limit.status_code == 422


def test_empty_database_returns_insufficient_data( empty_analytics_client):
    response = empty_analytics_client.get("/api/analytics")

    assert response.status_code == 200
    body = response.json()
    assert body["leads"]["scope"]["status"] == "insufficient_data"
    assert body["customers"]["scope"]["status"] == "insufficient_data"
    assert body["products"]["scope"]["status"] == "insufficient_data"
    assert body["campaigns"]["scope"]["status"] == "insufficient_data"
    assert body["follow_ups"]["scope"]["status"] == "insufficient_data"
    assert body["leads"]["conversion_outcome"]["conversion_rate_percent"] is None
    assert body["unavailable"]["status"] == "unavailable"


def test_unavailable_endpoint_and_read_only_behavior(analytics_client):
    unavailable = analytics_client.get("/api/analytics/unavailable")
    assert unavailable.status_code == 200
    assert unavailable.json()["status"] == "unavailable"
    assert "revenue" not in unavailable.json()["metrics"]

    mutation = analytics_client.post("/api/analytics")
    assert mutation.status_code == 405
