import pytest
from fastapi import Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.main import app
from app.models import User
from app.services.auth import get_current_user
from app.services.ownership import set_authenticated_user_id


def _authenticated_behavior_test_user(db=Depends(get_db)):
    user = User(
        id=1,
        email="behavior-test@example.com",
        password_hash="",
        display_name="Behavior test",
        is_active=True,
    )
    set_authenticated_user_id(db, user.id)
    return user


def owned_test_session(engine, user_id: int = 1) -> Session:
    db = Session(engine)
    if db.get(User, user_id) is None:
        db.add(User(
            id=user_id,
            email=f"test-owner-{user_id}@example.invalid",
            password_hash="",
            display_name="Test owner",
            is_active=True,
        ))
        db.commit()
    set_authenticated_user_id(db, user_id)
    return db


@pytest.fixture(autouse=True)
def authenticate_business_routes_for_behavior_tests(request):
    if request.module.__name__.endswith("test_auth"):
        yield
        return

    app.dependency_overrides[get_current_user] = _authenticated_behavior_test_user
    yield
    app.dependency_overrides.pop(get_current_user, None)
