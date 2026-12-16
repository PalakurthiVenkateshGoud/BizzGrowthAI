from math import ceil
from typing import Any

from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import BusinessDataset, DatasetVersion, Lead
from app.services.ownership import AUTHENTICATED_USER_ID_KEY

MIN_TOTAL_SAMPLES = 8
MIN_SAMPLES_PER_OUTCOME = 4
HOT_THRESHOLD = 0.70
WARM_THRESHOLD = 0.40


class LeadScoringModel:
    def __init__(self) -> None:
        self.pipeline: Pipeline | None = None
        self.metrics: dict[str, Any] | None = None
        self.last_result: dict[str, Any] | None = None

    @property
    def is_ready(self) -> bool:
        return self.pipeline is not None

    def clear(self) -> None:
        self.pipeline = None
        self.metrics = None
        self.last_result = None

    def train(
        self,
        db: Session,
        *,
        dataset_version_id: int | None = None,
    ) -> dict[str, Any]:
        query = db.query(Lead).filter(
            Lead.status.in_(("converted", "lost")),
            Lead.is_demo.is_(False),
            Lead.is_training_sample.is_(False),
        ).join(
            DatasetVersion,
            Lead.dataset_version_id == DatasetVersion.id,
            isouter=True,
        ).join(
            BusinessDataset,
            DatasetVersion.dataset_id == BusinessDataset.id,
            isouter=True,
        ).filter(
            (Lead.dataset_version_id.is_(None))
            | BusinessDataset.is_demo.is_(False)
        )
        if dataset_version_id is not None:
            query = query.filter(
                Lead.dataset_version_id == dataset_version_id,
                Lead.source_row_id.is_not(None),
            )
        labeled = query.all()
        historical = labeled

        if dataset_version_id is not None:
            records = historical
            training_source = f"dataset_version:{dataset_version_id}"
        else:
            records = historical
            training_source = "historical"

        positives = sum(lead.status == "converted" for lead in records)
        negatives = sum(lead.status == "lost" for lead in records)
        sample_counts = {"converted": positives, "lost": negatives, "total": len(records)}
        if not self._has_enough_data(records):
            self.clear()
            result = {
                "status": "insufficient_data",
                "model_ready": False,
                "message": (
                    f"Need at least {MIN_TOTAL_SAMPLES} labeled leads and "
                    f"{MIN_SAMPLES_PER_OUTCOME} examples of both Converted and Lost."
                ),
                "sample_counts": sample_counts,
                "training_source": training_source,
                "dataset_version_id": dataset_version_id,
            }
            self.last_result = result
            return result

        features = [[lead.source, lead.engagement_score] for lead in records]
        targets = [1 if lead.status == "converted" else 0 for lead in records]
        smallest_class = min(positives, negatives)
        holdout_count = max(
            4,
            ceil(len(records) * 0.25),
            ceil(len(records) * 2 / smallest_class),
        )
        test_size = holdout_count / len(records)

        x_train, x_test, y_train, y_test = train_test_split(
            features,
            targets,
            test_size=test_size,
            random_state=42,
            stratify=targets,
        )
        evaluation_model = self._new_pipeline()
        evaluation_model.fit(x_train, y_train)
        predicted = evaluation_model.predict(x_test)
        probabilities = evaluation_model.predict_proba(x_test)[:, 1]

        metrics = {
            "accuracy": round(float(accuracy_score(y_test, predicted)), 4),
            "precision": round(float(precision_score(y_test, predicted, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, predicted, zero_division=0)), 4),
            "roc_auc": round(float(roc_auc_score(y_test, probabilities)), 4),
            "confusion_matrix": confusion_matrix(y_test, predicted, labels=[0, 1]).tolist(),
            "evaluation_samples": len(y_test),
        }

        final_model = self._new_pipeline()
        final_model.fit(features, targets)
        self.pipeline = final_model
        self.metrics = metrics
        result = {
            "status": "trained",
            "model_ready": True,
            "message": "Lead conversion model trained and evaluated successfully.",
            "sample_counts": sample_counts,
            "training_samples": len(records),
            "training_source": training_source,
            "dataset_version_id": dataset_version_id,
            "evaluation": metrics,
            "classification_thresholds": {
                "hot": HOT_THRESHOLD,
                "warm": WARM_THRESHOLD,
            },
        }
        self.last_result = result
        return result

    def predict(self, lead: Lead) -> dict[str, Any]:
        if self.pipeline is None:
            raise RuntimeError("The lead conversion model has not been trained.")
        probability = round(float(self.pipeline.predict_proba(
            [[lead.source, lead.engagement_score]]
        )[0, 1]), 4)
        classification = self.classify(probability)
        return {
            "score": round(probability * 100),
            "conversion_probability": probability,
            "classification": classification,
        }

    @staticmethod
    def classify(probability: float) -> str:
        if probability >= HOT_THRESHOLD:
            return "Hot"
        if probability >= WARM_THRESHOLD:
            return "Warm"
        return "Cold"

    @staticmethod
    def _has_enough_data(records: list[Lead]) -> bool:
        converted = sum(lead.status == "converted" for lead in records)
        lost = sum(lead.status == "lost" for lead in records)
        return (
            len(records) >= MIN_TOTAL_SAMPLES
            and converted >= MIN_SAMPLES_PER_OUTCOME
            and lost >= MIN_SAMPLES_PER_OUTCOME
        )

    @staticmethod
    def _new_pipeline() -> Pipeline:
        features = ColumnTransformer(
            transformers=[
                ("source", OneHotEncoder(handle_unknown="ignore"), [0]),
            ],
            remainder="passthrough",
        )
        return Pipeline([
            ("features", features),
            ("classifier", LogisticRegression(
                class_weight="balanced",
                max_iter=1000,
                random_state=42,
            )),
        ])


lead_scoring_model = LeadScoringModel()
_scoped_models: dict[tuple[Engine, int, int | None], LeadScoringModel] = {}


def model_for_session(
    db: Session,
    *,
    dataset_version_id: int | None = None,
) -> LeadScoringModel:
    user_id = db.info.get(AUTHENTICATED_USER_ID_KEY)
    if not isinstance(user_id, int) and dataset_version_id is None:
        return lead_scoring_model

    scope_user_id = user_id if isinstance(user_id, int) else 0
    key = (db.get_bind(), scope_user_id, dataset_version_id)
    model = _scoped_models.get(key)
    if model is None:
        model = LeadScoringModel()
        _scoped_models[key] = model
    return model


def clear_scoped_models() -> None:
    for model in _scoped_models.values():
        model.clear()
    _scoped_models.clear()
