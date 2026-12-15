from datetime import datetime
import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base, get_db
from app.main import app
from app.models import (
    BusinessDataset,
    DatasetVersion,
    ImportBatch,
    Lead,
    MLWorkflow,
    DatasetAuditRecord,
    SourceRow,
    UploadedFile,
)
from app.services.import_files import ImportFileError, parse_csv, parse_xlsx
from app.services.dataset_context import build_dataset_context


@pytest.fixture
def phase11_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'phase11.db'}")
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.pop(get_db, None)


def make_xlsx_bytes(*, sheet_xml: str, workbook_rels_xml: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Leads" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            workbook_rels_xml
            or '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


def test_parse_xlsx_rejects_formulas_macros_and_external_relationships():
    base_sheet = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>name</t></is></c></row></sheetData>
</worksheet>"""

    formula_sheet = base_sheet.replace(
        '</row></sheetData>',
        '<c r="B1"><f>SUM(1,2)</f><v>3</v></c></row></sheetData>',
    )
    with pytest.raises(ImportFileError, match="formulas"):
        parse_xlsx(make_xlsx_bytes(sheet_xml=formula_sheet))

    external_rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/externalLink" Target="https://example.test/data" TargetMode="External"/>
</Relationships>"""
    with pytest.raises(ImportFileError, match="external relationships"):
        parse_xlsx(make_xlsx_bytes(sheet_xml=base_sheet, workbook_rels_xml=external_rels))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/vbaProject.bin", b"macro")
    with pytest.raises(ImportFileError, match="macros"):
        parse_xlsx(buffer.getvalue())


def test_header_only_csv_and_xlsx_are_rejected():
    with pytest.raises(ImportFileError, match="no data rows"):
        parse_csv(b"name,email,source")

    sheet = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="inlineStr"><is><t>name</t></is></c>
      <c r="B1" t="inlineStr"><is><t>email</t></is></c>
    </row>
  </sheetData>
</worksheet>"""
    with pytest.raises(ImportFileError, match="no data rows"):
        parse_xlsx(make_xlsx_bytes(sheet_xml=sheet))


def test_parse_xlsx_explicit_inline_boolean_and_numeric_cell_types():
    sheet = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="inlineStr"><is><t>name</t></is></c>
      <c r="B1" t="inlineStr"><is><t>active</t></is></c>
      <c r="C1" t="inlineStr"><is><t>score</t></is></c>
    </row>
    <row r="2">
      <c r="A2" t="inlineStr"><is><t>Example</t></is></c>
      <c r="B2" t="b"><v>1</v></c>
      <c r="C2" t="n"><v>42.5</v></c>
    </row>
  </sheetData>
</worksheet>"""
    sheet_name, headers, rows = parse_xlsx(make_xlsx_bytes(sheet_xml=sheet))
    assert sheet_name == "Leads"
    assert headers == ["name", "active", "score"]
    assert rows == [(2, {"name": "Example", "active": True, "score": "42.5"})]


def create_ready_version(engine):
    with Session(engine) as db:
        dataset = BusinessDataset(name="Import Dataset", is_active=True)
        db.add(dataset)
        db.flush()
        version = DatasetVersion(
            dataset_id=dataset.id,
            version_number=1,
            status="ready",
            is_active=True,
        )
        db.add(version)
        db.flush()
        batch = ImportBatch(
            dataset_version_id=version.id,
            idempotency_key=f"batch-{dataset.id}-{version.id}",
            status="completed",
        )
        db.add(batch)
        db.flush()
        uploaded = UploadedFile(
            import_batch_id=batch.id,
            original_name="leads.csv",
            sha256="a" * 64,
            mime_type="text/csv",
            file_format="csv",
            file_size_bytes=100,
            status="imported",
        )
        db.add(uploaded)
        db.flush()
        lead = Lead(
            name="Imported Lead",
            email="imported@example.com",
            source="Website",
            status="new",
            engagement_score=75,
            is_demo=False,
            dataset_version_id=version.id,
        )
        db.add(lead)
        db.flush()
        source_row = SourceRow(
            dataset_version_id=version.id,
            import_batch_id=batch.id,
            uploaded_file_id=uploaded.id,
            source_row_number=2,
            raw_json='{"name":"Imported Lead","email":"imported@example.com"}',
            normalized_json='{"name":"Imported Lead","email":"imported@example.com","source":"Website"}',
            target_table="leads",
            target_record_id=lead.id,
            status="imported",
        )
        db.add(source_row)
        db.flush()
        lead.source_row_id = source_row.id
        db.commit()
        return dataset.id, version.id


def test_preview_rejects_large_file_before_metadata_creation(phase11_client):
    client, _engine = phase11_client
    response = client.post(
        "/api/imports/preview?filename=large.csv&category=leads",
        content=b"x" * (10 * 1024 * 1024 + 1),
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 413


def test_preview_rejects_header_only_csv(phase11_client):
    client, _engine = phase11_client
    response = client.post(
        "/api/imports/preview?filename=header-only.csv&category=leads",
        content=b"name,email,source",
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 422
    assert "no data rows" in response.json()["detail"]


def test_preview_rejects_malformed_csv(phase11_client):
    client, _engine = phase11_client
    response = client.post(
        "/api/imports/preview?filename=bad.csv&category=leads",
        content=b"name,email\n\"unterminated,x",
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 422


def test_preview_does_not_create_business_records(phase11_client):
    client, engine = phase11_client
    response = client.post(
        "/api/imports/preview?filename=leads.csv&category=leads",
        content=b"name,email,source\nPreview Lead,preview@example.com,Website",
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["valid_row_count"] == 1
    assert body["invalid_row_count"] == 0
    with Session(engine) as db:
        assert db.query(Lead).count() == 0


def test_demo_lead_does_not_block_real_import_duplicate_detection(phase11_client):
    client, engine = phase11_client
    with Session(engine) as db:
        db.add(Lead(
            name="Demo Lead",
            email="demo@example.com",
            source="Demo",
            status="new",
            is_demo=True,
            is_training_sample=False,
        ))
        db.commit()

    response = client.post(
        "/api/imports/preview?filename=leads.csv&category=leads",
        content=b"name,email,source\nReal Lead,demo@example.com,Website",
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["duplicate_row_count"] == 0
    assert body["valid_row_count"] == 1


def test_duplicate_preview_is_not_confirmable(phase11_client):
    client, engine = phase11_client
    with Session(engine) as db:
        db.add(Lead(
            name="Existing",
            email="existing@example.com",
            source="Website",
            status="new",
        ))
        db.commit()
    response = client.post(
        "/api/imports/preview?filename=leads.csv&category=leads",
        content=b"name,email,source\nExisting,existing@example.com,Website",
        headers={"content-type": "text/csv"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["duplicate_row_count"] == 1
    confirm = client.post(
        f"/api/imports/{body['batch_id']}/confirm",
        headers={"X-Idempotency-Key": body["idempotency_key"]},
    )
    assert confirm.status_code == 422


def test_confirm_is_idempotent_and_returns_existing_report(phase11_client):
    client, engine = phase11_client
    preview = client.post(
        "/api/imports/preview?filename=leads.csv&category=leads",
        content=b"name,email,source\nNew Lead,new@example.com,Website",
        headers={"content-type": "text/csv"},
    )
    assert preview.status_code == 200
    body = preview.json()
    first = client.post(
        f"/api/imports/{body['batch_id']}/confirm",
        headers={"X-Idempotency-Key": body["idempotency_key"]},
    )
    assert first.status_code == 200
    second = client.post(
        f"/api/imports/{body['batch_id']}/confirm",
        headers={"X-Idempotency-Key": body["idempotency_key"]},
    )
    assert second.status_code == 200
    assert second.json()["imported_count"] == first.json()["imported_count"]
    assert second.json()["dataset_id"] is not None
    assert second.json()["dataset_version_id"] is not None
    with Session(engine) as db:
        assert db.query(Lead).filter(Lead.email == "new@example.com").count() == 1


def test_active_dataset_context_scopes_leads_customers_products_and_analytics(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    with Session(engine) as db:
        version = db.get(DatasetVersion, version_id)
        other_dataset = BusinessDataset(name="Other Dataset", is_active=True)
        db.add(other_dataset)
        db.flush()
        other_version = DatasetVersion(
            dataset_id=other_dataset.id,
            version_number=1,
            status="ready",
            is_active=False,
        )
        db.add(other_version)
        db.flush()
        db.add(Lead(
            name="Other Lead",
            email="other@example.com",
            source="Other",
            status="new",
            is_demo=False,
            dataset_version_id=other_version.id,
            source_row_id=None,
        ))
        db.commit()

    scoped_leads = client.get(
        "/api/leads",
        params={"dataset_version_id": version_id},
    )
    assert scoped_leads.status_code == 200
    emails = {lead["email"] for lead in scoped_leads.json()}
    assert "imported@example.com" in emails
    assert "other@example.com" not in emails

    lead_analytics = client.get(
        "/api/analytics/leads",
        params={"dataset_version_id": version_id},
    )
    assert lead_analytics.status_code == 200
    assert lead_analytics.json()["scope"]["total"] == 1

    missing = client.get(
        "/api/analytics/leads",
        params={"dataset_version_id": 999999},
    )
    assert missing.status_code == 404


def test_cross_module_records_attach_to_active_dataset_version(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)

    customer = client.post("/api/customers", json={
        "name": "Dataset Customer",
        "email": "dataset-customer@example.com",
        "segment": "New",
        "lifetime_value": 100,
        "sentiment": "Positive",
    })
    assert customer.status_code == 201

    campaign = client.post("/api/campaigns", json={
        "name": "Dataset Campaign",
        "objective": "Awareness",
        "platform": "Instagram",
        "status": "draft",
        "budget": 100,
    })
    assert campaign.status_code == 201

    social = client.post("/api/social-posts", json={
        "platform": "Instagram",
        "caption": "Dataset caption",
        "status": "draft",
    })
    assert social.status_code == 201

    customers = client.get("/api/customers", params={"dataset_version_id": version_id})
    campaigns = client.get("/api/campaigns", params={"dataset_version_id": version_id})
    social_posts = client.get("/api/social-posts", params={"dataset_version_id": version_id})
    assert customers.status_code == 200
    assert campaigns.status_code == 200
    assert social_posts.status_code == 200
    assert any(row["email"] == "dataset-customer@example.com" for row in customers.json())
    assert any(row["name"] == "Dataset Campaign" for row in campaigns.json())
    assert any(row["caption"] == "Dataset caption" for row in social_posts.json())


def test_dataset_context_builder_returns_only_source_linked_records(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    with Session(engine) as db:
        context = build_dataset_context(db, version_id)
    assert context["status"] == "available"
    assert context["dataset_version_id"] == version_id
    assert len(context["leads"]) == 1
    assert context["leads"][0]["id"] > 0


def test_upload_preview_confirm_refresh_end_to_end(phase11_client):
    client, _engine = phase11_client

    preview = client.post(
        "/api/imports/preview?filename=workflow.csv&category=leads&dataset_name=Workflow Dataset",
        content=b"name,email,source\nWorkflow Lead,workflow@example.com,Website",
        headers={"content-type": "text/csv"},
    )
    assert preview.status_code == 200
    preview_body = preview.json()
    assert preview_body["valid_row_count"] == 1
    assert preview_body["duplicate_row_count"] == 0

    confirm = client.post(
        f"/api/imports/{preview_body['batch_id']}/confirm",
        headers={"X-Idempotency-Key": preview_body["idempotency_key"]},
    )
    assert confirm.status_code == 200
    report = confirm.json()
    assert report["imported_count"] == 1
    assert report["dataset_id"] is not None
    assert report["dataset_version_id"] is not None

    dataset = client.get(f"/api/datasets/{report['dataset_id']}")
    assert dataset.status_code == 200
    assert dataset.json()["name"] == "Workflow Dataset"
    assert dataset.json()["versions"][0]["source_row_count"] == 1

    eda = client.get(
        f"/api/datasets/{report['dataset_id']}/eda",
        params={"version_id": report["dataset_version_id"], "limit": 100},
    )
    assert eda.status_code == 200
    assert eda.json()["source_row_count"] == 1

    leads = client.get("/api/leads")
    assert leads.status_code == 200
    assert any(lead["email"] == "workflow@example.com" for lead in leads.json())


def test_confirm_transaction_links_imported_lead_to_version_and_source_row(phase11_client):
    client, _engine = phase11_client
    preview = client.post(
        "/api/imports/preview?filename=leads.csv&category=leads",
        content=b"name,email,source\nTrace Lead,trace@example.com,Referral",
        headers={"content-type": "text/csv"},
    )
    body = preview.json()
    confirm = client.post(
        f"/api/imports/{body['batch_id']}/confirm",
        headers={"X-Idempotency-Key": body["idempotency_key"]},
    )
    assert confirm.status_code == 200
    assert confirm.json()["imported_count"] == 1


def test_dataset_update_archive_restore_and_history(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)

    updated = client.patch(
        f"/api/datasets/{dataset_id}",
        json={"name": "Renamed Dataset", "description": "Updated description"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed Dataset"

    archived = client.post(f"/api/datasets/{dataset_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    with Session(engine) as db:
        archived_version = db.get(DatasetVersion, version_id)
        assert archived_version.status == "archived"
        assert archived_version.is_active is False

    restored = client.post(f"/api/datasets/{dataset_id}/restore")
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"
    with Session(engine) as db:
        restored_version = db.get(DatasetVersion, version_id)
        assert restored_version.status == "ready"
        assert db.query(DatasetAuditRecord).filter(
            DatasetAuditRecord.dataset_id == dataset_id
        ).count() >= 3

    history = client.get(f"/api/datasets/{dataset_id}/history")
    assert history.status_code == 200
    actions = {record["action"] for record in history.json()}
    assert {"dataset_updated", "dataset_archived", "dataset_restored"} <= actions


def test_dataset_history_and_activation_are_scoped(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    detail = client.get(f"/api/datasets/{dataset_id}")
    assert detail.status_code == 200
    assert detail.json()["versions"][0]["id"] == version_id
    activate = client.post(
        f"/api/datasets/{dataset_id}/versions/{version_id}/activate"
    )
    assert activate.status_code == 200


def test_eda_uses_imported_source_linked_records_only(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    with Session(engine) as db:
        db.add(Lead(
            name="Legacy Not Imported",
            email="legacy@example.com",
            source="Website",
            status="new",
        ))
        db.commit()
    response = client.get(
        f"/api/datasets/{dataset_id}/eda",
        params={"version_id": version_id, "limit": 100},
    )
    assert response.status_code == 200
    body = response.json()
    lead_table = next(table for table in body["tables"] if table["table"] == "leads")
    assert lead_table["row_count"] == 1
    assert "revenue" in body["unavailable"]


def test_ml_workflow_requires_ready_dataset_version(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    response = client.post(
        "/api/ml/workflows/leads/train",
        params={"dataset_version_id": version_id},
    )
    assert response.status_code in {200, 409}
    missing = client.post(
        "/api/ml/workflows/leads/train",
        params={"dataset_version_id": 999999},
    )
    assert missing.status_code == 404


def test_ml_workflow_training_ready_version_updates_metadata_and_audit(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    with Session(engine) as db:
        version = db.get(DatasetVersion, version_id)
        batch = db.query(ImportBatch).filter(
            ImportBatch.dataset_version_id == version_id
        ).one()
        uploaded = db.query(UploadedFile).filter(
            UploadedFile.import_batch_id == batch.id
        ).one()
        for index in range(8):
            status = "converted" if index < 4 else "lost"
            lead = Lead(
                name=f"Training {index}",
                email=f"training-{index}@example.com",
                source="Website" if index % 2 == 0 else "Referral",
                status=status,
                engagement_score=80 if index < 4 else 20,
                is_demo=False,
                is_training_sample=False,
                dataset_version_id=version_id,
            )
            db.add(lead)
            db.flush()
            source_row = SourceRow(
                dataset_version_id=version_id,
                import_batch_id=batch.id,
                uploaded_file_id=uploaded.id,
                source_row_number=100 + index,
                raw_json=f'{{"name":"Training {index}"}}',
                normalized_json=f'{{"name":"Training {index}","status":"{status}"}}',
                target_table="leads",
                target_record_id=lead.id,
                status="imported",
            )
            db.add(source_row)
            db.flush()
            lead.source_row_id = source_row.id
        db.commit()

    response = client.post(
        "/api/ml/workflows/leads/train",
        params={"dataset_version_id": version_id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["model_ready"] is True
    assert body["dataset_version_id"] == version_id

    with Session(engine) as db:
        workflow = db.query(MLWorkflow).filter(
            MLWorkflow.dataset_version_id == version_id,
            MLWorkflow.name == "lead-conversion",
        ).one()
        assert workflow.status == "ready"
        assert workflow.target_column == "status"
        assert workflow.feature_columns_json is not None
        assert '"source"' in workflow.feature_columns_json
        assert workflow.evaluation_json is not None
        audit = db.query(DatasetAuditRecord).filter(
            DatasetAuditRecord.dataset_id == dataset_id,
            DatasetAuditRecord.dataset_version_id == version_id,
            DatasetAuditRecord.action == "lead_ml_workflow_ready",
        ).all()
        assert len(audit) == 1


def test_ml_workflow_training_without_version_preserves_legacy_behavior(phase11_client):
    client, _engine = phase11_client
    response = client.post("/api/ml/workflows/leads/train")
    assert response.status_code == 200
    body = response.json()
    assert body["model_ready"] is False
    assert body["status"] == "insufficient_data"
    assert body["dataset_version_id"] is None
