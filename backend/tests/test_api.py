import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.lead_scoring import clear_scoped_models, lead_scoring_model


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_demo_seed_status(client):
    response = client.get("/api/seed/status")
    assert response.status_code == 200
    body = response.json()
    assert body["demo"] is True
    assert isinstance(body["counts"]["leads"], int)


def test_lead_crud_validation_and_filters(client):
    created = client.post("/api/leads", json={
        "name": "Test Lead",
        "email": "test.lead@example.com",
        "phone": "9876543210",
        "source": "Website",
        "status": "new",
        "engagement_score": 73,
        "is_demo": False,
    })
    assert created.status_code == 201
    lead = created.json()

    listed = client.get("/api/leads", params={"search": "Test Lead"})
    assert listed.status_code == 200
    assert any(item["id"] == lead["id"] for item in listed.json())
    assert client.post("/api/leads", json={
        "name": "Forged Score",
        "email": "forged@example.com",
        "source": "Website",
        "score": 99,
    }).status_code == 422
    assert client.post("/api/leads", json={
        "name": "Invalid Engagement",
        "email": "invalid.engagement@example.com",
        "source": "Website",
        "engagement_score": 101,
    }).status_code == 422

    updated = client.patch(f"/api/leads/{lead['id']}", json={"status": "contacted"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "contacted"

    deleted = client.delete(f"/api/leads/{lead['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/leads/{lead['id']}").status_code == 404

    invalid = client.post("/api/leads", json={"name": "", "email": "not-an-email"})
    assert invalid.status_code == 422


def test_remaining_resource_crud_routes(client):
    payloads = [
        ("/api/customers", {
            "name": "Test Customer", "email": "test.customer@example.com",
            "segment": "Engaged", "lifetime_value": 1200,
            "sentiment": "Positive", "is_demo": False,
        }),
        ("/api/products", {
            "name": "Test Product", "category": "Software",
            "description": "Test product", "price": 999,
            "in_stock": True, "is_demo": False,
        }),
        ("/api/campaigns", {
            "name": "Test Campaign", "objective": "Awareness",
            "platform": "Email", "status": "draft", "budget": 1000,
            "approved": False, "is_demo": False,
        }),
        ("/api/follow-ups", {
            "due_at": "2030-01-15T10:30:00",
            "status": "pending", "channel": "email",
            "message": "Test follow-up", "is_demo": False,
        }),
        ("/api/conversations", {
            "title": "Test Chat", "role": "user",
            "content": "Hello", "is_demo": False,
        }),
        ("/api/settings", {
            "key": "test_setting", "value": "enabled", "is_demo": False,
        }),
    ]

    for prefix, payload in payloads:
        created = client.post(prefix, json=payload)
        assert created.status_code == 201, (prefix, created.text)
        record_id = created.json()["id"]
        assert client.get(f"{prefix}/{record_id}").status_code == 200
        assert client.patch(f"{prefix}/{record_id}", json={"is_demo": True}).status_code == 200
        assert client.delete(f"{prefix}/{record_id}").status_code == 204


def test_lead_model_training_prediction_and_prioritization(client):
    normal_leads = client.get("/api/leads")
    assert normal_leads.status_code == 200
    assert all(not lead["is_training_sample"] for lead in normal_leads.json())
    created_ids = []
    for index in range(12):
        for outcome, engagement in (("converted", 72 + index), ("lost", 12 + index)):
            response = client.post("/api/leads", json={
                "name": f"Scoring {outcome} {index}",
                "email": f"scoring.{outcome}.{index}@example.com",
                "source": "Website" if index % 2 else "Referral",
                "status": outcome,
                "engagement_score": engagement,
                "is_demo": True,
            })
            assert response.status_code == 201
            created_ids.append(response.json()["id"])

    try:
        trained = client.post("/api/leads/model/train")
        assert trained.status_code == 200
        training_result = trained.json()
        assert training_result["status"] == "trained"
        assert training_result["training_samples"] >= 24
        assert training_result["evaluation"]["evaluation_samples"] > 0

        created = client.post("/api/leads", json={
            "name": "Scoring Prospect",
            "email": "scoring.prospect@example.com",
            "source": "Website",
            "engagement_score": 91,
        })
        assert created.status_code == 201
        prospect = created.json()
        created_ids.append(prospect["id"])
        assert 0 <= prospect["conversion_probability"] <= 1
        assert prospect["score"] == round(prospect["conversion_probability"] * 100)
        assert prospect["classification"] in {"Hot", "Warm", "Cold"}

        priorities = client.get("/api/leads/prioritized")
        assert priorities.status_code == 200
        assert any(item["id"] == prospect["id"] for item in priorities.json())
        assert all(item["is_demo"] is False for item in priorities.json())

        rescored = client.post(f"/api/leads/{prospect['id']}/score")
        assert rescored.status_code == 200
        assert rescored.json()["conversion_probability"] == prospect["conversion_probability"]
    finally:
        for record_id in created_ids:
            client.delete(f"/api/leads/{record_id}")
        lead_scoring_model.clear()
        clear_scoped_models()
