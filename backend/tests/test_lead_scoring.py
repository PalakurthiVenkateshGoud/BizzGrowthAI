from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.models import Lead
from app.services.lead_scoring import (
    LeadScoringModel,
    clear_scoped_models,
    model_for_session,
)
from app.services.ownership import set_authenticated_user_id


def test_training_reports_insufficient_labeled_data(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'insufficient.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            Lead(name="Converted A", email="a@example.com", source="Website", status="converted"),
            Lead(name="Lost A", email="b@example.com", source="Referral", status="lost"),
            Lead(name="Open A", email="c@example.com", source="Instagram", status="new"),
        ])
        db.commit()
        result = LeadScoringModel().train(db)

    assert result["status"] == "insufficient_data"
    assert result["model_ready"] is False
    assert result["sample_counts"] == {"converted": 1, "lost": 1, "total": 2}


def test_training_never_uses_demo_or_training_sample_outcomes(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'demo-training.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            Lead(
                name=f"Demo {status} {index}",
                email=f"demo-{status}-{index}@example.com",
                source="Website",
                status=status,
                is_demo=True,
            )
            for status in ("converted", "lost")
            for index in range(4)
        ])
        result = LeadScoringModel().train(db)

    assert result["status"] == "insufficient_data"
    assert result["sample_counts"] == {"converted": 0, "lost": 0, "total": 0}


def test_training_evaluates_and_predicts_from_labeled_outcomes(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'training.db'}")
    Base.metadata.create_all(engine)
    model = LeadScoringModel()
    with Session(engine) as db:
        db.add_all([
            Lead(
                name=f"Converted {index}",
                email=f"converted{index}@example.com",
                source="Website" if index % 2 else "Referral",
                status="converted",
                engagement_score=70 + index,
            )
            for index in range(12)
        ])
        db.add_all([
            Lead(
                name=f"Lost {index}",
                email=f"lost{index}@example.com",
                source="Website" if index % 2 else "Referral",
                status="lost",
                engagement_score=10 + index,
            )
            for index in range(12)
        ])
        db.commit()

        result = model.train(db)
        assert result["status"] == "trained"
        assert result["evaluation"]["evaluation_samples"] > 0
        assert 0 <= result["evaluation"]["accuracy"] <= 1
        assert 0 <= result["evaluation"]["roc_auc"] <= 1

        high_engagement = Lead(
            name="Prospective High",
            email="high@example.com",
            source="Website",
            status="new",
            engagement_score=95,
        )
        low_engagement = Lead(
            name="Prospective Low",
            email="low@example.com",
            source="Website",
            status="new",
            engagement_score=10,
        )
        high_prediction = model.predict(high_engagement)
        low_prediction = model.predict(low_engagement)
        assert high_prediction["conversion_probability"] > low_prediction["conversion_probability"]
        assert high_prediction["score"] == round(high_prediction["conversion_probability"] * 100)


def test_scoped_model_state_is_separate_by_owner_and_dataset_version(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'scoped-models.db'}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            set_authenticated_user_id(db, 101)
            first_version_model = model_for_session(db, dataset_version_id=11)
            another_version_model = model_for_session(db, dataset_version_id=12)
            first_version_model.last_result = {"status": "trained"}

            assert model_for_session(db, dataset_version_id=11) is first_version_model
            assert another_version_model.last_result is None

            set_authenticated_user_id(db, 202)
            other_owner_model = model_for_session(db, dataset_version_id=11)
            assert other_owner_model.last_result is None
            assert other_owner_model is not first_version_model
    finally:
        clear_scoped_models()
