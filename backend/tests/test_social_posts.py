from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.main import app
from app.models import SocialPost
from app.schemas.entities import (
    SocialPostCreate,
    SocialPostResponse,
    SocialPostUpdate,
)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def _create_post(client: TestClient, **overrides) -> dict:
    payload = {
        "platform": "Instagram",
        "caption": f"Social post test {uuid4()}",
    }
    payload.update(overrides)
    response = client.post("/api/social-posts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_social_post_table_is_created_and_model_round_trips(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'social_posts.db'}")
    Base.metadata.create_all(engine)

    assert "social_posts" in inspect(engine).get_table_names()

    with Session(engine) as db:
        post = SocialPost(
            platform="Instagram",
            caption="A planned social post",
            planned_at=datetime(2030, 1, 15, 10, 30),
        )
        db.add(post)
        db.commit()
        db.refresh(post)

        response = SocialPostResponse.model_validate(post)

    assert response.id == post.id
    assert response.status == "draft"
    assert response.planned_at == datetime(2030, 1, 15, 10, 30, tzinfo=timezone.utc)
    assert response.created_at.tzinfo == timezone.utc


def test_social_post_create_validates_and_normalizes_fields():
    post = SocialPostCreate(
        platform=" Instagram ",
        caption="  A caption  ",
        planned_at="2030-01-15T10:30:00+05:30",
        status="planned",
    )

    assert post.platform == "Instagram"
    assert post.caption == "A caption"
    assert post.status == "planned"
    assert post.planned_at == datetime(2030, 1, 15, 5, 0, tzinfo=timezone.utc)
    assert SocialPostCreate(platform="LinkedIn", caption="Draft").planned_at is None


@pytest.mark.parametrize(
    "payload",
    [
        {"platform": "Instagram", "caption": ""},
        {"platform": "Instagram", "caption": "   "},
        {"platform": "", "caption": "A caption"},
        {"platform": "Instagram", "caption": "A caption", "status": "published"},
    ],
)
def test_social_post_create_rejects_invalid_fields(payload):
    with pytest.raises(ValidationError):
        SocialPostCreate.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"caption": ""},
        {"caption": "   "},
        {"caption": None},
        {"platform": None},
        {"status": "published"},
        {"status": None},
    ],
)
def test_social_post_update_rejects_invalid_fields(payload):
    with pytest.raises(ValidationError):
        SocialPostUpdate.model_validate(payload)


def test_social_post_crud_persists_partial_updates_and_clears_planned_at(client):
    post = _create_post(
        client,
        status="planned",
        planned_at="2030-01-15T10:30:00+05:30",
    )
    post_id = post["id"]

    try:
        assert post["status"] == "planned"
        assert post["planned_at"] == "2030-01-15T05:00:00Z"

        retrieved = client.get(f"/api/social-posts/{post_id}")
        assert retrieved.status_code == 200
        assert retrieved.json()["caption"] == post["caption"]
        assert client.get(f"/api/social-posts/{post_id}/images").json() == []

        updated = client.put(
            f"/api/social-posts/{post_id}",
            json={"caption": "Updated caption only"},
        )
        assert updated.status_code == 200
        assert updated.json()["caption"] == "Updated caption only"
        assert updated.json()["status"] == "planned"
        assert updated.json()["planned_at"] == post["planned_at"]

        cleared = client.put(
            f"/api/social-posts/{post_id}",
            json={"planned_at": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["planned_at"] is None

        persisted = client.get(f"/api/social-posts/{post_id}")
        assert persisted.status_code == 200
        assert persisted.json()["planned_at"] is None
    finally:
        client.delete(f"/api/social-posts/{post_id}")

    deleted = client.get(f"/api/social-posts/{post_id}")
    assert deleted.status_code == 404


def test_social_post_list_filters_by_platform_status_and_inclusive_dates(client):
    platform = f"Platform-{uuid4()}"
    posts = [
        _create_post(
            client,
            platform=platform,
            status="planned",
            planned_at="2030-01-15T00:00:00Z",
        ),
        _create_post(
            client,
            platform=platform,
            status="draft",
            planned_at="2030-01-15T23:59:59.999999Z",
        ),
        _create_post(
            client,
            platform=f"Other-{uuid4()}",
            status="planned",
            planned_at="2030-01-16T10:00:00Z",
        ),
    ]
    post_ids = {post["id"] for post in posts}

    try:
        platform_filtered = client.get(
            "/api/social-posts",
            params={"platform": platform},
        )
        assert platform_filtered.status_code == 200
        assert {post["id"] for post in platform_filtered.json()} == {
            posts[0]["id"],
            posts[1]["id"],
        }

        status_filtered = client.get(
            "/api/social-posts",
            params={"status": "planned"},
        )
        assert status_filtered.status_code == 200
        assert {post["id"] for post in status_filtered.json()} >= {
            posts[0]["id"],
            posts[2]["id"],
        }

        date_filtered = client.get(
            "/api/social-posts",
            params={
                "platform": platform,
                "status": "planned",
                "start_date": "2030-01-15",
                "end_date": "2030-01-15",
            },
        )
        assert date_filtered.status_code == 200
        assert [post["id"] for post in date_filtered.json()] == [posts[0]["id"]]

        inclusive_end = client.get(
            "/api/social-posts",
            params={
                "start_date": "2030-01-15",
                "end_date": "2030-01-15",
            },
        )
        assert inclusive_end.status_code == 200
        assert {posts[0]["id"], posts[1]["id"]}.issubset(
            {post["id"] for post in inclusive_end.json()}
        )
    finally:
        for post_id in post_ids:
            client.delete(f"/api/social-posts/{post_id}")


@pytest.mark.parametrize(
    "payload",
    [
        {"platform": "Instagram"},
        {"caption": "Caption without a platform"},
        {"platform": "Instagram", "caption": "   "},
        {"platform": "Instagram", "caption": "Caption", "status": "published"},
    ],
)
def test_social_post_api_rejects_invalid_create_payloads(client, payload):
    response = client.post("/api/social-posts", json=payload)
    assert response.status_code == 422


def test_social_post_api_validates_filters_dates_and_not_found_ids(client):
    assert client.get(
        "/api/social-posts",
        params={"start_date": "2030-01-16", "end_date": "2030-01-15"},
    ).status_code == 422
    assert client.get("/api/social-posts", params={"status": "published"}).status_code == 422
    assert client.get("/api/social-posts", params={"start_date": "not-a-date"}).status_code == 422

    missing_id = 2_147_483_647
    assert client.get(f"/api/social-posts/{missing_id}").status_code == 404
    assert client.get("/api/social-posts/0").status_code == 422
    assert client.put(
        "/api/social-posts/2147483648",
        json={"caption": "Updated"},
    ).status_code == 422
    assert client.delete("/api/social-posts/0").status_code == 422
    assert client.put(
        f"/api/social-posts/{missing_id}",
        json={"caption": "Updated"},
    ).status_code == 404
    assert client.delete(f"/api/social-posts/{missing_id}").status_code == 404
