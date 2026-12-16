import asyncio
import json
from collections import Counter
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import assistant as assistant_routes
from app.api.routes import campaigns as campaign_routes
from app.api.routes.seed_status import remove_sample_data, seed_status
from app.database.connection import Base, get_db, init_db
from app.database.seed import seed_demo_dataset
from app.main import app
from app.models import (
    BusinessDataset,
    Campaign,
    Customer,
    DatasetVersion,
    FollowUp,
    Lead,
    SourceRow,
    Transaction,
    User,
)
from app.services.auth import get_current_user
from app.services.dataset_context import (
    build_dataset_context,
    build_marketing_dataset_context,
)
from app.services.analytics import AnalyticsFilters, lead_analytics
from app.services.ownership import set_authenticated_user_id
from app.services.groq import CampaignGenerationContent


@pytest.fixture
def demo_store(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'demo-dataset.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for owner_id in (1, 2, 3):
            db.add(User(
                id=owner_id,
                email=f"demo-owner-{owner_id}@example.invalid",
                password_hash="",
                display_name=f"Demo Owner {owner_id}",
                is_active=True,
            ))
        uploaded = BusinessDataset(
            name="Existing Upload",
            owner_id=1,
            is_active=True,
            is_demo=False,
        )
        db.add(uploaded)
        db.flush()
        db.add(DatasetVersion(
            dataset_id=uploaded.id,
            owner_id=1,
            version_number=1,
            status="ready",
            is_active=True,
        ))
        db.add(Customer(
            name="Existing Customer",
            email="existing.customer@example.invalid",
            owner_id=1,
            is_demo=False,
        ))
        db.commit()
        owner_one = seed_demo_dataset(db, 1, populate_dashboard=False)
        db.commit()
        owner_two = seed_demo_dataset(db, 2, populate_dashboard=False)
        db.commit()
    try:
        yield engine, owner_one, owner_two
    finally:
        engine.dispose()


@pytest.fixture
def owner_two_client(demo_store):
    engine, _, owner_two = demo_store
    previous_overrides = app.dependency_overrides.copy()

    def override_get_db():
        with Session(engine) as db:
            yield db

    def override_user(db: Session = Depends(get_db)):
        user = db.get(User, 2)
        assert user is not None
        set_authenticated_user_id(db, 2)
        return user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_user
    client = TestClient(app)
    try:
        yield client, owner_two["dataset_version_id"]
    finally:
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_demo_seed_is_idempotent_owned_and_preserves_existing_active_data(demo_store):
    engine, owner_one, owner_two = demo_store
    assert owner_one["created"] == 85
    assert owner_two["created"] == 85

    with Session(engine) as db:
        owner_one_demo = db.get(BusinessDataset, owner_one["dataset_id"])
        owner_one_version = db.get(DatasetVersion, owner_one["dataset_version_id"])
        assert owner_one_demo is not None and owner_one_demo.is_demo
        assert owner_one_demo.is_active is False
        assert owner_one_version is not None and owner_one_version.is_active is False
        active_upload = db.query(BusinessDataset).filter(
            BusinessDataset.owner_id == 1,
            BusinessDataset.name == "Existing Upload",
        ).one()
        assert active_upload.is_active is True
        assert db.query(Customer).filter(Customer.owner_id == 1).count() == 21

        owner_two_demo = db.get(BusinessDataset, owner_two["dataset_id"])
        assert owner_two_demo is not None and owner_two_demo.is_active is True
        repeated = seed_demo_dataset(db, 2, populate_dashboard=False)
        db.commit()
        assert repeated["created"] == 0
        assert repeated["dataset_version_id"] == owner_two["dataset_version_id"]

        version_id = owner_two["dataset_version_id"]
        counts = {
            "leads": db.query(Lead).filter(Lead.dataset_version_id == version_id).count(),
            "customers": db.query(Customer).filter(Customer.dataset_version_id == version_id).count(),
            "transactions": db.query(Transaction).filter(Transaction.dataset_version_id == version_id).count(),
            "campaigns": db.query(Campaign).filter(Campaign.dataset_version_id == version_id).count(),
            "follow_ups": db.query(FollowUp).filter(FollowUp.dataset_version_id == version_id).count(),
        }
        assert counts == {
            "leads": 25,
            "customers": 20,
            "transactions": 20,
            "campaigns": 5,
            "follow_ups": 15,
        }
        source_rows = db.query(SourceRow).filter(
            SourceRow.dataset_version_id == version_id,
        ).all()
        assert len(source_rows) == 85
        assert all(row.target_record_id is not None for row in source_rows)

        customers = {
            customer.id
            for customer in db.query(Customer).filter(Customer.dataset_version_id == version_id)
        }
        leads = {
            lead.id
            for lead in db.query(Lead).filter(Lead.dataset_version_id == version_id)
        }
        transactions = db.query(Transaction).filter(
            Transaction.dataset_version_id == version_id,
        ).all()
        assert all(transaction.customer_id in customers for transaction in transactions)
        follow_ups = db.query(FollowUp).filter(
            FollowUp.dataset_version_id == version_id,
        ).all()
        assert all(
            (follow_up.lead_id in leads) ^ (follow_up.customer_id in customers)
            for follow_up in follow_ups
        )
        campaigns = db.query(Campaign).filter(
            Campaign.dataset_version_id == version_id,
        ).all()
        for campaign in campaigns:
            metadata = json.loads(campaign.generation_metadata or "{}")
            assert set(metadata["audience_customer_ids"]) <= customers
            assert set(metadata["audience_lead_ids"]) <= leads
            assert set(metadata["performance_metrics"]) == {"reach", "clicks", "conversions"}


def test_demo_seed_refuses_to_duplicate_existing_contacts(demo_store):
    engine, _, _ = demo_store
    with Session(engine) as db:
        db.add(Customer(
            name="Existing Dataset 1 Customer",
            email="d1.customer001@example.com",
            owner_id=3,
            is_demo=False,
        ))
        db.commit()
        with pytest.raises(ValueError, match="avoid duplicate records"):
            seed_demo_dataset(db, 3)
        assert db.query(Customer).filter(Customer.owner_id == 3).count() == 1
        assert db.query(BusinessDataset).filter(
            BusinessDataset.owner_id == 3,
            BusinessDataset.is_demo.is_(True),
        ).count() == 0


def test_demo_marker_migration_preserves_existing_dataset_row():
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE business_datasets ("
                "id INTEGER PRIMARY KEY, name VARCHAR(160) NOT NULL, "
                "description TEXT, is_active BOOLEAN NOT NULL DEFAULT 1, "
                "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO business_datasets "
                "(id, name, description, is_active, created_at, updated_at) "
                "VALUES (7, 'Existing dataset', 'Preserve me', 1, "
                "'2026-01-01 00:00:00', '2026-01-02 00:00:00')"
            )
        init_db(engine)
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT id, name, description, is_active, is_demo "
                "FROM business_datasets WHERE id = 7"
            ).one()
        assert row == (7, "Existing dataset", "Preserve me", 1, 0)
    finally:
        engine.dispose()


def test_transaction_dataset_migration_preserves_existing_rows():
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE transactions ("
                "id INTEGER PRIMARY KEY, reference VARCHAR(100) NOT NULL, "
                "customer_id INTEGER NOT NULL, amount NUMERIC(12, 2) NOT NULL, "
                "currency VARCHAR(3) NOT NULL, status VARCHAR(20) NOT NULL, "
                "occurred_at DATETIME NOT NULL, description VARCHAR(255), "
                "created_at DATETIME)"
            )
            connection.exec_driver_sql(
                "INSERT INTO transactions "
                "(id, reference, customer_id, amount, currency, status, occurred_at) "
                "VALUES (9, 'legacy-order', 4, 125.00, 'USD', 'completed', "
                "'2026-01-03 00:00:00')"
            )
        init_db(engine)
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT id, reference, amount, is_demo, dataset_version_id, source_row_id "
                "FROM transactions WHERE id = 9"
            ).one()
        assert row == (9, "legacy-order", 125, 0, None, None)
    finally:
        engine.dispose()


def test_demo_dashboard_volumes_and_lead_campaign_mutations_are_persisted(
    demo_store,
    owner_two_client,
):
    engine, _, _ = demo_store
    client, version_id = owner_two_client
    with Session(engine) as db:
        seed_result = seed_demo_dataset(db, 2)
        db.commit()
        assert seed_result["created"] > 20000

        assert db.query(Lead).filter(Lead.dataset_version_id == version_id).count() == 15045
        assert db.query(Customer).filter(Customer.dataset_version_id == version_id).count() == 8420
        assert db.query(Transaction).filter(Transaction.dataset_version_id == version_id).count() == 54
        assert db.query(Campaign).filter(Campaign.dataset_version_id == version_id).count() == 7
        assert db.query(FollowUp).filter(
            FollowUp.dataset_version_id == version_id,
            FollowUp.status == "pending",
        ).count() >= 125

    dashboard = client.get(
        "/api/analytics",
        params={"dataset_version_id": version_id},
    ).json()
    assert dashboard["leads"]["scope"]["total"] == 15045
    assert 32 <= dashboard["leads"]["conversion_outcome"]["conversion_rate_percent"] <= 45
    assert dashboard["customers"]["scope"]["total"] == 8420
    assert dashboard["revenue"]["net_sales"] == 40509
    active_campaigns = client.get(
        "/api/analytics/campaigns",
        params={"dataset_version_id": version_id, "status": "active"},
    ).json()
    assert active_campaigns["scope"]["total"] == 7
    pending_follow_ups = client.get(
        "/api/analytics/follow-ups",
        params={"dataset_version_id": version_id, "status": "pending"},
    ).json()
    assert pending_follow_ups["scope"]["total"] >= 125

    with Session(engine) as db:
        generated_lead = db.query(Lead).filter(
            Lead.dataset_version_id == version_id,
            Lead.email == "demo.scale.lead.15020@example.com",
        ).one()
        generated_customer = db.query(Customer).filter(
            Customer.dataset_version_id == version_id,
            Customer.email == "demo.scale.customer.08400@example.com",
        ).one()
        generated_lead_details = {
            "name": generated_lead.name,
            "email": generated_lead.email,
            "status": generated_lead.status,
        }
        generated_customer_details = {
            "name": generated_customer.name,
            "email": generated_customer.email,
            "segment": generated_customer.segment,
        }
    lead_answer = client.post(
        "/api/assistant/generate",
        json={
            "task": "data_question",
            "prompt": f"What is the email and status for lead {generated_lead_details['name']}?",
            "dataset_version_id": version_id,
        },
    )
    assert lead_answer.status_code == 201
    lead_answer_text = lead_answer.json()["assistant_message"]["content"]
    assert generated_lead_details["email"] in lead_answer_text
    assert generated_lead_details["status"] in lead_answer_text
    customer_answer = client.post(
        "/api/assistant/generate",
        json={
            "task": "data_question",
            "prompt": f"What is {generated_customer_details['name']}'s email and segment?",
            "dataset_version_id": version_id,
        },
    )
    assert customer_answer.status_code == 201
    customer_answer_text = customer_answer.json()["assistant_message"]["content"]
    assert generated_customer_details["email"] in customer_answer_text
    assert generated_customer_details["segment"] in customer_answer_text

    created_customer = client.post(
        "/api/customers",
        json={
            "name": "Demo Dynamic Dashboard Customer",
            "email": "demo.dynamic.customer@example.com",
            "segment": "Core",
            "lifetime_value": 250,
            "sentiment": "Positive",
            "is_demo": False,
        },
    )
    assert created_customer.status_code == 201
    customer_id = created_customer.json()["id"]
    assert client.get(
        "/api/analytics",
        params={"dataset_version_id": version_id},
    ).json()["customers"]["scope"]["total"] == 8421

    completed_transaction = client.post(
        "/api/transactions",
        json={
            "reference": "DEMO-DYNAMIC-SALE-1",
            "customer_id": customer_id,
            "amount": "500.00",
            "currency": "USD",
            "status": "completed",
            "occurred_at": datetime.utcnow().isoformat(),
            "dataset_version_id": version_id,
        },
    )
    assert completed_transaction.status_code == 201
    assert client.get(
        "/api/analytics",
        params={"dataset_version_id": version_id},
    ).json()["revenue"]["net_sales"] == 41009
    refund_transaction = client.post(
        "/api/transactions",
        json={
            "reference": "DEMO-DYNAMIC-REFUND-1",
            "customer_id": customer_id,
            "amount": "100.00",
            "currency": "USD",
            "status": "refunded",
            "occurred_at": datetime.utcnow().isoformat(),
            "dataset_version_id": version_id,
        },
    )
    assert refund_transaction.status_code == 201
    assert client.get(
        "/api/analytics",
        params={"dataset_version_id": version_id},
    ).json()["revenue"]["net_sales"] == 40909

    created_lead = client.post(
        "/api/leads",
        json={
            "name": "Demo Dynamic Dashboard Lead",
            "email": "demo.dynamic.dashboard@example.com",
            "source": "Website",
            "status": "new",
            "engagement_score": 70,
        },
    )
    assert created_lead.status_code == 201
    lead_id = created_lead.json()["id"]
    assert any(
        item["id"] == lead_id
        for item in client.get(
            "/api/leads",
            params={"dataset_version_id": version_id, "search": "Demo Dynamic Dashboard Lead"},
        ).json()
    )
    assert client.get(
        "/api/analytics",
        params={"dataset_version_id": version_id},
    ).json()["leads"]["scope"]["total"] == 15046
    created_follow_up = client.post(
        "/api/follow-ups",
        json={
            "lead_id": lead_id,
            "customer_id": None,
            "due_at": "2027-01-15T12:00:00Z",
            "status": "pending",
            "priority": "high",
            "channel": "email",
            "message": "Demo-only reminder.",
        },
    )
    assert created_follow_up.status_code == 201
    follow_up_id = created_follow_up.json()["id"]
    assert client.get(
        "/api/analytics/follow-ups",
        params={"dataset_version_id": version_id, "status": "pending"},
    ).json()["scope"]["total"] >= 126
    assert client.patch(
        f"/api/follow-ups/{follow_up_id}",
        json={"status": "completed"},
    ).status_code == 200
    assert client.get(
        "/api/analytics/follow-ups",
        params={"dataset_version_id": version_id, "status": "pending"},
    ).json()["scope"]["total"] >= 125
    assert client.delete(f"/api/leads/{lead_id}").status_code == 204
    assert client.get(
        "/api/analytics",
        params={"dataset_version_id": version_id},
    ).json()["leads"]["scope"]["total"] == 15045

    created_campaign = client.post(
        "/api/campaigns",
        json={
            "name": "Demo Dynamic Dashboard Campaign",
            "objective": "Increase awareness",
            "platform": "Instagram",
            "status": "active",
            "budget": 500,
            "content": "Demo draft for review.",
            "approved": False,
            "is_demo": False,
        },
    )
    assert created_campaign.status_code == 201
    campaign_id = created_campaign.json()["id"]
    assert any(
        item["id"] == campaign_id
        for item in client.get(
            "/api/campaigns",
            params={"dataset_version_id": version_id},
        ).json()
    )
    assert client.get(
        "/api/analytics/campaigns",
        params={"dataset_version_id": version_id, "status": "active"},
    ).json()["scope"]["total"] == 8
    assert client.patch(
        f"/api/campaigns/{campaign_id}",
        json={"status": "paused"},
    ).status_code == 200
    assert client.get(
        "/api/analytics/campaigns",
        params={"dataset_version_id": version_id, "status": "active"},
    ).json()["scope"]["total"] == 7
    assert client.delete(f"/api/campaigns/{campaign_id}").status_code == 204
    with Session(engine) as db:
        repeated_seed = seed_demo_dataset(db, 2)
        db.commit()
        assert repeated_seed["created"] == 0
    assert client.get(
        "/api/analytics/campaigns",
        params={"dataset_version_id": version_id, "status": "active"},
    ).json()["scope"]["total"] == 7


def test_active_demo_analytics_api_and_assistant_use_seeded_records(
    demo_store,
    owner_two_client,
):
    engine, _, _ = demo_store
    client, version_id = owner_two_client
    try:
        leads = client.get(
            "/api/leads",
            params={"dataset_version_id": version_id},
        )
        customers = client.get(
            "/api/customers",
            params={"dataset_version_id": version_id, "demo": "false"},
        )
        campaigns = client.get(
            "/api/campaigns",
            params={"dataset_version_id": version_id, "demo": "false"},
        )
        follow_ups = client.get(
            "/api/follow-ups",
            params={"dataset_version_id": version_id, "demo": "false"},
        )
        assert len(leads.json()) == 25
        assert len(customers.json()) == 20
        assert len(campaigns.json()) == 5
        assert len(follow_ups.json()) == 15
        dashboard = client.get(
            "/api/analytics",
            params={"dataset_version_id": version_id},
        )
        assert dashboard.status_code == 200
        snapshot = dashboard.json()
        assert snapshot["leads"]["scope"]["total"] == 25
        assert sum(item["count"] for item in snapshot["leads"]["status_distribution"]) == 25
        assert sum(item["count"] for item in snapshot["leads"]["source_distribution"]) == 25
        assert snapshot["customers"]["scope"]["total"] == 20
        assert snapshot["campaigns"]["scope"]["total"] == 5
        assert snapshot["follow_ups"]["scope"]["total"] == 15
        assert len(snapshot["follow_ups"]["priority_items"]) == 5
        assert campaigns.json()[0]["performance_metrics"] is not None

        with Session(engine) as db:
            lead_records = db.query(Lead).filter(
                Lead.dataset_version_id == version_id,
            ).all()
            customer_records = db.query(Customer).filter(
                Customer.dataset_version_id == version_id,
            ).all()
            campaign_records = db.query(Campaign).filter(
                Campaign.dataset_version_id == version_id,
            ).all()
            follow_up_records = db.query(FollowUp).filter(
                FollowUp.dataset_version_id == version_id,
            ).all()

            def distribution(records, attribute):
                counts = Counter(getattr(record, attribute) for record in records)
                return [
                    {"value": value, "count": count}
                    for value, count in sorted(
                        counts.items(),
                        key=lambda item: (-item[1], item[0]),
                    )
                ]

            assert snapshot["leads"]["status_distribution"] == distribution(
                lead_records,
                "status",
            )
            assert snapshot["leads"]["source_distribution"] == distribution(
                lead_records,
                "source",
            )
            converted = sum(record.status == "converted" for record in lead_records)
            lost = sum(record.status == "lost" for record in lead_records)
            outcome = snapshot["leads"]["conversion_outcome"]
            assert outcome == {
                "converted": converted,
                "lost": lost,
                "denominator": converted + lost,
                "conversion_rate_percent": round(
                    converted * 100.0 / (converted + lost),
                    4,
                ),
                "status": "ready",
            }
            assert snapshot["customers"]["segment_distribution"] == distribution(
                customer_records,
                "segment",
            )
            assert snapshot["customers"]["stored_sentiment_distribution"] == distribution(
                customer_records,
                "sentiment",
            )
            assert snapshot["campaigns"]["status_distribution"] == distribution(
                campaign_records,
                "status",
            )
            assert snapshot["campaigns"]["planned_budget"]["value"] == sum(
                campaign.budget for campaign in campaign_records
            )
            assert snapshot["follow_ups"]["status_distribution"] == distribution(
                follow_up_records,
                "status",
            )
            priority_status = {"overdue": 0, "pending": 1}
            priority_value = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
            expected_priority = sorted(
                (
                    record
                    for record in follow_up_records
                    if record.status in ("pending", "overdue")
                ),
                key=lambda record: (
                    priority_status[record.status],
                    priority_value[record.priority],
                    record.due_at,
                    record.id,
                ),
            )[:5]
            priority_items = snapshot["follow_ups"]["priority_items"]
            assert [item["id"] for item in priority_items] == [
                record.id for record in expected_priority
            ]
            lead_names = {record.id: record.name for record in lead_records}
            customer_names = {record.id: record.name for record in customer_records}
            for item in priority_items:
                contact_name = (
                    lead_names[item["lead_id"]]
                    if item["lead_id"] is not None
                    else customer_names[item["customer_id"]]
                )
                assert item["contact_name"] == contact_name

            customer = db.query(Customer).filter(
                Customer.dataset_version_id == version_id,
            ).order_by(Customer.id.asc()).first()
            lead = db.query(Lead).filter(
                Lead.dataset_version_id == version_id,
            ).order_by(Lead.id.asc()).first()
            assert customer is not None and lead is not None
            transactions = db.query(Transaction).filter(
                Transaction.dataset_version_id == version_id,
            ).all()
            customer_details = {
                "name": customer.name,
                "email": customer.email,
                "segment": customer.segment,
                "sentiment": customer.sentiment,
            }
            lead_details = {
                "name": lead.name,
                "email": lead.email,
                "source": lead.source,
                "status": lead.status,
            }
            transaction = db.query(Transaction).filter(
                Transaction.dataset_version_id == version_id,
            ).order_by(Transaction.id.asc()).first()
            assert transaction is not None
            transaction_reference = transaction.reference
            gross = sum(
                (transaction.amount for transaction in transactions if transaction.status == "completed"),
                Decimal("0"),
            )
            refunds = sum(
                (transaction.amount for transaction in transactions if transaction.status == "refunded"),
                Decimal("0"),
            )
            revenue = snapshot["revenue"]["currency_breakdown"][0]
            assert revenue["gross_sales"] == float(gross)
            assert revenue["refunds"] == float(refunds)
            assert revenue["net_sales"] == float(gross - refunds)
            assert revenue["transaction_count"] == sum(
                transaction.status in ("completed", "refunded")
                for transaction in transactions
            )

        customer_answer = client.post(
            "/api/assistant/generate",
            json={
                "task": "data_question",
                "prompt": f"Tell me about {customer_details['name']}: email, segment, lifetime value, sentiment, transactions, and follow-ups.",
                "dataset_version_id": version_id,
            },
        )
        assert customer_answer.status_code == 201
        customer_text = customer_answer.json()["assistant_message"]["content"]
        assert customer_details["email"] in customer_text
        assert customer_details["segment"] in customer_text
        assert customer_details["sentiment"] in customer_text

        lead_answer = client.post(
            "/api/assistant/generate",
            json={
                "task": "data_question",
                "prompt": f"Tell me about lead {lead_details['name']}: email, source, status, and follow-ups.",
                "dataset_version_id": version_id,
            },
        )
        assert lead_answer.status_code == 201
        lead_text = lead_answer.json()["assistant_message"]["content"]
        assert lead_details["email"] in lead_text
        assert lead_details["source"] in lead_text
        assert lead_details["status"] in lead_text

        transaction_answer = client.post(
            "/api/assistant/generate",
            json={
                "task": "data_question",
                "prompt": f"Show the details for transaction {transaction_reference}.",
                "dataset_version_id": version_id,
            },
        )
        assert transaction_answer.status_code == 201
        assert transaction_reference in transaction_answer.json()["assistant_message"]["content"]

        campaign_question = client.post(
            "/api/assistant/generate",
            json={
                "task": "data_question",
                "prompt": "List campaigns and their audiences and performance.",
                "dataset_version_id": version_id,
            },
        )
        assert campaign_question.status_code == 201
        campaign_text = campaign_question.json()["assistant_message"]["content"]
        assert campaigns.json()[0]["name"] in campaign_text
        assert "reach" in campaign_text

        with Session(engine) as db:
            lead_id = db.query(Lead.id).filter(
                Lead.dataset_version_id == version_id,
            ).order_by(Lead.id.asc()).first()[0]
            customer_id = db.query(Customer.id).filter(
                Customer.dataset_version_id == version_id,
            ).order_by(Customer.id.asc()).first()[0]
        for target in (
            {"lead_id": lead_id, "customer_id": None},
            {"lead_id": None, "customer_id": customer_id},
        ):
            created_follow_up = client.post(
                "/api/follow-ups",
                json={
                    **target,
                    "due_at": "2026-12-30T12:00:00Z",
                    "status": "pending",
                    "priority": "high",
                    "channel": "email",
                    "message": "Demo-only reminder.",
                },
            )
            assert created_follow_up.status_code == 201
            created_follow_up_json = created_follow_up.json()
            assert (
                created_follow_up_json["lead_id"] == target["lead_id"]
                and created_follow_up_json["customer_id"] == target["customer_id"]
            )

        changed_lead = client.patch(
            f"/api/leads/{lead_id}",
            json={"status": "interested"},
        )
        assert changed_lead.status_code == 200
        new_lead = client.post(
            "/api/leads",
            json={
                "name": "New Demo Test Lead",
                "email": "new.demo.test@example.com",
                "source": "Website",
                "status": "new",
                "engagement_score": 55,
            },
        )
        assert new_lead.status_code == 201
        updated_dashboard = client.get(
            "/api/analytics",
            params={"dataset_version_id": version_id},
        ).json()
        assert updated_dashboard["leads"]["scope"]["total"] == 26
        assert updated_dashboard["follow_ups"]["scope"]["total"] == 17
        assert sum(
            item["count"]
            for item in updated_dashboard["leads"]["status_distribution"]
        ) == 26
        assert any(
            item["value"] == "interested" and item["count"] > 0
            for item in updated_dashboard["leads"]["status_distribution"]
        )
        with Session(engine) as db:
            assert db.query(FollowUp).filter(
                FollowUp.dataset_version_id == version_id,
            ).count() == 17
    finally:
        pass


def test_demo_tagged_records_are_available_to_assistant_and_generation_context(
    demo_store,
    owner_two_client,
):
    engine, _, _ = demo_store
    client, version_id = owner_two_client
    with Session(engine) as db:
        lead = Lead(
            name="Tagged Demo Lead",
            email="tagged.demo.lead@example.com",
            source="Website",
            status="new",
            owner_id=2,
            dataset_version_id=version_id,
            is_demo=True,
        )
        customer = Customer(
            name="Tagged Demo Customer",
            email="tagged.demo.customer@example.com",
            owner_id=2,
            dataset_version_id=version_id,
            is_demo=True,
        )
        db.add_all([lead, customer])
        db.commit()

        dataset_context = build_dataset_context(
            db,
            version_id,
            question="Tell me about Tagged Demo Lead.",
        )
        marketing_context = build_marketing_dataset_context(db, version_id)

    assert dataset_context["question_matches"] is True
    assert dataset_context["leads"][0]["email"] == "tagged.demo.lead@example.com"
    assert marketing_context is not None
    assert marketing_context["record_counts"]["leads"] == 26
    assert marketing_context["record_counts"]["customers"] == 21

    response = client.post(
        "/api/assistant/generate",
        json={
            "task": "data_question",
            "prompt": "Tell me about Tagged Demo Lead.",
            "dataset_version_id": version_id,
        },
    )
    assert response.status_code == 201
    assert "tagged.demo.lead@example.com" in response.json()["assistant_message"]["content"]


def test_deleting_lead_removes_its_linked_follow_ups(demo_store, owner_two_client):
    engine, _, _ = demo_store
    client, version_id = owner_two_client
    with Session(engine) as db:
        lead = Lead(
            name="E2E Lead for Delete",
            email="e2e.lead.delete@example.com",
            source="Website",
            owner_id=2,
            dataset_version_id=version_id,
        )
        db.add(lead)
        db.flush()
        follow_up = FollowUp(
            lead_id=lead.id,
            due_at=datetime(2099, 1, 1),
            status="pending",
            channel="email",
            owner_id=2,
            dataset_version_id=version_id,
        )
        db.add(follow_up)
        db.commit()
        lead_id = lead.id

    response = client.delete(f"/api/leads/{lead_id}")
    assert response.status_code == 204
    with Session(engine) as db:
        assert db.query(FollowUp).filter(FollowUp.lead_id == lead_id).count() == 0


def test_campaign_and_social_generation_receive_active_dataset_context(
    demo_store,
    owner_two_client,
    monkeypatch,
):
    engine, _, _ = demo_store
    client, version_id = owner_two_client
    generation_calls = {}
    try:
        with Session(engine) as db:
            customers = db.query(Customer).filter(
                Customer.dataset_version_id == version_id,
            ).order_by(Customer.id.asc()).limit(2).all()
            leads = db.query(Lead).filter(
                Lead.dataset_version_id == version_id,
            ).order_by(Lead.id.asc()).limit(2).all()

        async def fake_campaign_generator(**kwargs):
            generation_calls["campaign"] = kwargs
            return CampaignGenerationContent(
                headlines=["A thoughtful next step"],
                marketing_copy="Explore a more intentional way to grow.",
                calls_to_action=["Learn more"],
                hashtags=["#SmallBusiness"],
                target_audience_suggestion="Small business owners",
                strategy="Focus on a clear, practical message.",
            ), "groq-test-model"

        async def fake_social_generator(**kwargs):
            generation_calls["social"] = kwargs
            return "A thoughtful next step for your business."

        monkeypatch.setattr(
            campaign_routes,
            "generate_marketing_campaign",
            fake_campaign_generator,
        )
        monkeypatch.setattr(
            assistant_routes,
            "generate_marketing_content",
            fake_social_generator,
        )

        campaign_response = client.post(
            "/api/campaigns/generate",
            json={
                "campaign_name": "Demo Context Test",
                "business_or_product": "BizzGrowthAI demo",
                "objective": "Increase awareness",
                "target_audience": "Small business owners",
                "occasion": "Year-end planning",
                "platform": "Email",
                "budget": 100,
                "tone": "Friendly",
                "audience_customer_ids": [item.id for item in customers],
                "audience_lead_ids": [item.id for item in leads],
                "dataset_version_id": version_id,
            },
        )
        assert campaign_response.status_code == 201
        campaign_context = generation_calls["campaign"]["dataset_context"]
        assert campaign_context["record_counts"] == {
            "leads": 25,
            "customers": 20,
            "transactions": 20,
            "campaigns": 5,
            "follow_ups": 15,
        }
        assert "@" not in json.dumps(campaign_context)
        assert "d1.customer" not in json.dumps(campaign_context)

        social_response = client.post(
            "/api/assistant/generate",
            json={
                "task": "social_caption",
                "prompt": "Write a social caption about growing a business.",
                "platform": "Instagram",
                "dataset_version_id": version_id,
            },
        )
        assert social_response.status_code == 201
        social_context = generation_calls["social"]["dataset_context"]
        assert social_context["record_counts"]["customers"] == 20
        assert "@" not in json.dumps(social_context)
    finally:
        pass


def test_groq_content_prompt_receives_aggregated_demo_context(monkeypatch):
    from app.services import groq

    monkeypatch.setattr(groq, "settings", SimpleNamespace(
        groq_api_key="test-key",
        groq_model="test-groq-model",
        groq_timeout_seconds=45,
    ))
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": "Build trust with thoughtful, customer-focused updates.",
            }}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, path, json):
            captured["path"] = path
            captured["payload"] = json
            return FakeResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: FakeClient())
    context = {
        "dataset_name": "Demo Business Dataset",
        "record_counts": {"leads": 25, "customers": 20},
        "customers_by_segment": {"Loyal": 6},
    }
    generated = asyncio.run(groq.generate_marketing_content(
        task="social_caption",
        prompt="Write a caption introducing our business.",
        business_type=None,
        product=None,
        product_details=None,
        target_audience=None,
        platform="Instagram",
        tone="Friendly",
        objective=None,
        dataset_context=context,
    ))
    prompt = captured["payload"]["messages"][-1]["content"]
    assert captured["path"] == "/chat/completions"
    assert captured["payload"]["model"] == "test-groq-model"
    assert "Demo Business Dataset" in prompt
    assert "customers_by_segment" in prompt
    assert generated.startswith("Build trust")


def test_demo_seed_handles_string_transaction_amounts(demo_store):
    engine, _, owner_two = demo_store

    with Session(engine) as db:
        transaction = db.query(Transaction).filter(
            Transaction.dataset_version_id == owner_two["dataset_version_id"],
        ).first()
        assert transaction is not None

        transaction.amount = "1500.00"
        db.commit()

        result = seed_demo_dataset(db, 2)
        assert result["dataset_version_id"] == owner_two["dataset_version_id"]


def test_sample_dataset_is_excluded_from_analytics_and_removal_is_owner_scoped(
    demo_store,
):
    engine, owner_one, owner_two = demo_store
    with Session(engine) as db:
        set_authenticated_user_id(db, 2)
        sample_counts = seed_status(db)["counts"]
        assert sample_counts["leads"] == 25
        assert sample_counts["customers"] == 20
        assert sample_counts["transactions"] == 20
        analytics = lead_analytics(
            db,
            AnalyticsFilters(dataset_version_id=owner_two["dataset_version_id"]),
        )
        assert analytics["scope"]["status"] == "insufficient_data"
        assert analytics["scope"]["total"] == 0

        result = remove_sample_data(db)
        assert result["status"] == "removed"
        assert sum(seed_status(db)["counts"].values()) == 0

    with Session(engine) as db:
        assert db.query(Lead).filter(
            Lead.dataset_version_id == owner_two["dataset_version_id"],
        ).count() == 0
        assert db.query(Lead).filter(
            Lead.dataset_version_id == owner_one["dataset_version_id"],
        ).count() == 25
