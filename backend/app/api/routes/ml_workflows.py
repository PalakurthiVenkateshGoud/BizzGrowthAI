import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import DatasetAuditRecord, Lead, MLWorkflow
from app.services.dataset_context import resolve_dataset_context
from app.services.lead_scoring import model_for_session

router = APIRouter()


@router.get("/ml/workflows")
def list_ml_workflows(
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    workflows = (
        db.query(MLWorkflow)
        .order_by(MLWorkflow.updated_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": workflow.id,
            "dataset_version_id": workflow.dataset_version_id,
            "name": workflow.name,
            "target_column": workflow.target_column,
            "feature_columns": json.loads(workflow.feature_columns_json) if workflow.feature_columns_json else [],
            "model_type": workflow.model_type,
            "model_metadata": json.loads(workflow.model_metadata_json) if workflow.model_metadata_json else {},
            "evaluation": json.loads(workflow.evaluation_json) if workflow.evaluation_json else None,
            "artifact_status": workflow.artifact_status,
            "artifact_key": workflow.artifact_key,
            "status": workflow.status,
            "created_at": workflow.created_at,
            "updated_at": workflow.updated_at,
        }
        for workflow in workflows
    ]


@router.post("/ml/workflows/leads/train")
def train_lead_workflow(
    dataset_version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    version = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
    if dataset_version_id is not None and version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    if version is not None and version.status != "ready":
        raise HTTPException(status_code=409, detail="Dataset version is not ready.")
    selected_version_id = version.id if version is not None else None
    model = model_for_session(db, dataset_version_id=selected_version_id)

    result = model.train(db, dataset_version_id=selected_version_id)
    workflow = None

    if result.get("model_ready"):
        lead_query = db.query(Lead).filter(
            Lead.status.notin_(("converted", "lost")),
            Lead.is_training_sample.is_(False),
        )
        if selected_version_id is not None:
            lead_query = lead_query.filter(
                Lead.dataset_version_id == selected_version_id,
                Lead.source_row_id.is_not(None),
            )
        for lead in lead_query.all():
            prediction = model.predict(lead)
            lead.score = prediction["score"]
            lead.conversion_probability = prediction["conversion_probability"]
            lead.classification = prediction["classification"]
        if selected_version_id is None:
            db.commit()

    if selected_version_id is not None:
        workflow = db.query(MLWorkflow).filter(
            MLWorkflow.dataset_version_id == selected_version_id,
            MLWorkflow.name == "lead-conversion",
        ).first()
        if workflow is None:
            workflow = MLWorkflow(
                dataset_version_id=selected_version_id,
                name="lead-conversion",
            )
            db.add(workflow)
        workflow.target_column = "status"
        workflow.feature_columns_json = json.dumps(
            ["source", "engagement_score"],
            ensure_ascii=False,
        )
        workflow.model_type = "scikit-learn LogisticRegression"
        workflow.model_metadata_json = json.dumps({
            "class_weight": "balanced",
            "random_state": 42,
            "feature_schema": ["source", "engagement_score"],
            "dataset_version_id": selected_version_id,
        })
        workflow.evaluation_json = json.dumps(
            result.get("evaluation"),
            ensure_ascii=False,
        ) if result.get("evaluation") is not None else None
        workflow.status = "ready" if result.get("model_ready") else "failed"
        workflow.artifact_status = "none"
        workflow.artifact_key = None
        db.add(DatasetAuditRecord(
            dataset_id=version.dataset_id,
            dataset_version_id=selected_version_id,
            action="lead_ml_workflow_" + workflow.status,
            details_json=json.dumps({
                "sample_counts": result.get("sample_counts"),
                "training_source": result.get("training_source"),
            }),
        ))
        db.commit()
        db.refresh(workflow)

    response = dict(result)
    if workflow is not None:
        response["workflow_id"] = workflow.id
    return response
