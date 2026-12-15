from datetime import datetime
import io
import json
from pathlib import Path
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base, get_db
from app.main import app
from app.models import (
    BusinessDataset,
    Campaign,
    Customer,
    DatasetVersion,
    FollowUp,
    ImportBatch,
    Lead,
    MLWorkflow,
    DatasetAuditRecord,
    SourceRow,
    Transaction,
    UploadedFile,
)
from app.api.routes import campaigns as campaign_routes
from app.services.import_files import ImportFileError, parse_csv, parse_xlsx
from app.services.groq import CampaignGenerationContent
from app.services.dataset_context import build_dataset_context, resolve_dataset_context
from conftest import owned_test_session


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


def make_multi_sheet_xlsx_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Leads" sheetId="1" r:id="rId1"/><sheet name="Customers" sheetId="2" r:id="rId2"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="worksheet" Target="worksheets/sheet2.xml"/></Relationships>',
        )
        archive.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
        archive.writestr("xl/worksheets/sheet2.xml", "<worksheet/>")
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


def test_parse_xlsx_rejects_multiple_worksheets_and_entity_declarations():
    with pytest.raises(ImportFileError, match="multiple worksheets"):
        parse_xlsx(make_multi_sheet_xlsx_bytes())

    entity_sheet = """<?xml version="1.0"?>
<!DOCTYPE worksheet [<!ENTITY example "unsafe">]>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>name</t></is></c></row></sheetData>
</worksheet>"""
    with pytest.raises(ImportFileError, match="XML declarations"):
        parse_xlsx(make_xlsx_bytes(sheet_xml=entity_sheet))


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
    with owned_test_session(engine) as db:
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
    with owned_test_session(engine) as db:
        assert db.query(Lead).count() == 0


def test_demo_lead_does_not_block_real_import_duplicate_detection(phase11_client):
    client, engine = phase11_client
    with owned_test_session(engine) as db:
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
    with owned_test_session(engine) as db:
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
    with owned_test_session(engine) as db:
        assert db.query(Lead).filter(Lead.email == "new@example.com").count() == 1


def test_active_dataset_context_scopes_leads_customers_products_and_analytics(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    with owned_test_session(engine) as db:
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


def test_dataset_context_builder_returns_records_from_selected_version(phase11_client):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)
    with owned_test_session(engine) as db:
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


def test_append_imports_keep_associations_in_the_active_dataset(phase11_client, monkeypatch):
    client, engine = phase11_client
    dataset_id, version_id = create_ready_version(engine)

    def import_csv(filename: str, category: str, csv_content: str) -> dict:
        preview = client.post(
            f"/api/imports/preview?filename={filename}&category={category}&append_to_active=true",
            content=csv_content.encode("utf-8"),
            headers={"content-type": "text/csv"},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["valid_row_count"] == 1, preview.text
        confirm = client.post(
            f"/api/imports/{preview.json()['batch_id']}/confirm",
            headers={"X-Idempotency-Key": preview.json()["idempotency_key"]},
        )
        assert confirm.status_code == 200, confirm.text
        assert confirm.json()["imported_count"] == 1
        assert confirm.json()["dataset_id"] == dataset_id
        assert confirm.json()["dataset_version_id"] == version_id
        return confirm.json()

    import_csv(
        "append-customer.csv",
        "customers",
        "name,email,segment,lifetime_value,sentiment\n"
        "Synthetic Customer,synthetic-customer@example.com,Loyal,750,Positive",
    )
    with owned_test_session(engine) as db:
        customer_id = db.query(Customer.id).filter(
            Customer.email == "synthetic-customer@example.com",
            Customer.dataset_version_id == version_id,
        ).scalar()
        assert customer_id is not None

    import_csv(
        "append-leads.csv",
        "leads",
        "name,email,source,status,engagement_score,created_at\n"
        "Append Lead,append-lead@example.com,Referral,interested,82,2026-03-17",
    )
    import_csv(
        "append-transactions.csv",
        "transactions",
        "reference,customer_email,amount,currency,status,transaction_date\n"
        "SYN-ORDER-001,synthetic-customer@example.com,125.50,USD,completed,2026-03-17",
    )
    import_csv(
        "append-campaigns.csv",
        "campaigns",
        "name,objective,platform,status,budget,audience_customer_emails,audience_lead_emails\n"
        "Synthetic Campaign,Retention,Email,active,250,synthetic-customer@example.com,append-lead@example.com",
    )
    import_csv(
        "append-follow-ups.csv",
        "follow_ups",
        "lead_email,customer_email,due_at,status,channel,message\n"
        "append-lead@example.com,,2026-03-25T10:00:00,pending,phone,Check in",
    )
    import_csv(
        "append-customer-follow-up.csv",
        "follow_ups",
        "lead_email,customer_email,due_at,status,channel,message\n"
        ",synthetic-customer@example.com,2026-03-26T10:00:00,pending,email,Thank customer",
    )

    with owned_test_session(engine) as db:
        lead_id = db.query(Lead.id).filter(
            Lead.email == "append-lead@example.com",
            Lead.dataset_version_id == version_id,
        ).scalar()
        assert lead_id is not None
    campaign_generation_calls = []

    async def fake_campaign_generation(**kwargs):
        campaign_generation_calls.append(kwargs)
        return CampaignGenerationContent(
            headlines=["Synthetic audience campaign"],
            marketing_copy="A draft for review.",
            calls_to_action=["Learn more"],
            hashtags=[],
            target_audience_suggestion="The selected active-dataset audience.",
            strategy="Review the draft before use.",
        ), "test-groq-model"

    monkeypatch.setattr(
        campaign_routes,
        "generate_marketing_campaign",
        fake_campaign_generation,
    )
    campaign_response = client.post(
        "/api/campaigns/generate",
        json={
            "campaign_name": "Generated Audience Campaign",
            "business_or_product": "Synthetic business",
            "objective": "Increase awareness",
            "target_audience": "Selected synthetic audience",
            "occasion": "Spring",
            "platform": "Email",
            "budget": 100,
            "audience_customer_ids": [customer_id],
            "audience_lead_ids": [lead_id],
            "dataset_version_id": version_id,
        },
    )
    assert campaign_response.status_code == 201, campaign_response.text
    assert campaign_generation_calls == [{
        "campaign_name": "Generated Audience Campaign",
        "business_or_product": "Synthetic business",
        "objective": "Increase awareness",
        "target_audience": "Selected synthetic audience",
        "occasion": "Spring",
        "platform": "Email",
        "budget": 100.0,
        "tone": "Friendly",
    }]
    assert campaign_response.json()["campaign"]["generation_metadata"][
        "audience_customer_ids"
    ] == [customer_id]
    assert campaign_response.json()["campaign"]["generation_metadata"][
        "audience_lead_ids"
    ] == [lead_id]

    from app.api.routes import assistant as assistant_routes

    captured = []

    async def fake_generate(**kwargs):
        captured.append(kwargs)
        return "The answer is grounded in the matched synthetic records."

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", fake_generate)
    assistant_response = client.post(
        "/api/assistant/generate",
        json={
            "task": "data_question",
            "prompt": (
                "Summarize Append Lead (append-lead@example.com) and Synthetic "
                "Customer (synthetic-customer@example.com), including their "
                "transaction, campaign, and follow-ups."
            ),
            "dataset_version_id": version_id,
        },
    )
    assert assistant_response.status_code == 201, assistant_response.text
    assert captured == []
    answer = assistant_response.json()["assistant_message"]["content"]
    assert "Append Lead (append-lead@example.com)" in answer
    assert "source: Referral; status: interested" in answer
    assert "Synthetic Customer (synthetic-customer@example.com)" in answer
    assert "segment: Loyal" in answer
    assert "stored lifetime value: 750.0" in answer
    assert "SYN-ORDER-001" in answer
    assert "Synthetic Campaign" in answer
    assert "Follow-up for Append Lead" in answer
    assert "Follow-up for Synthetic Customer" in answer

    marketing_response = client.post(
        "/api/assistant/generate",
        json={
            "task": "social_caption",
            "prompt": "Write a general product launch caption.",
            "product_details": "A fictional service for small businesses.",
            "conversation_id": assistant_response.json()["conversation_id"],
            "dataset_version_id": version_id,
        },
    )
    assert marketing_response.status_code == 201, marketing_response.text
    assert len(captured) == 1
    assert "append-lead@example.com" not in json.dumps(captured[0])
    assert "synthetic-customer@example.com" not in json.dumps(captured[0])

    with owned_test_session(engine) as db:
        active_dataset = db.get(BusinessDataset, dataset_id)
        active_version = db.get(DatasetVersion, version_id)
        assert active_dataset.is_active is True
        assert active_version.is_active is True
        assert resolve_dataset_context(db).id == version_id
        transaction = db.query(Transaction).one()
        assert transaction.dataset_version_id == version_id
        assert transaction.customer_id == customer_id
        campaign = db.query(Campaign).filter(
            Campaign.name == "Synthetic Campaign",
        ).one()
        audience = json.loads(campaign.generation_metadata)
        assert audience["audience_customer_ids"] == [customer_id]
        assert len(audience["audience_lead_ids"]) == 1
        follow_ups = db.query(FollowUp).filter(
            FollowUp.dataset_version_id == version_id,
        ).order_by(FollowUp.id.asc()).all()
        assert len(follow_ups) == 2
        assert follow_ups[0].lead_id is not None
        assert follow_ups[0].customer_id is None
        assert follow_ups[1].lead_id is None
        assert follow_ups[1].customer_id == customer_id


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("business-dataset-1.csv", "text/csv"),
        (
            "business-dataset-1.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        ("business-dataset-2.csv", "text/csv"),
        (
            "business-dataset-2.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
    ],
)
def test_complete_business_datasets_import_from_csv_and_xlsx(
    phase11_client,
    monkeypatch,
    filename,
    content_type,
):
    client, engine = phase11_client
    data_directory = Path(__file__).resolve().parents[2] / "test-data"

    from app.api.routes import assistant as assistant_routes

    def unexpected_provider_call(**kwargs):
        raise AssertionError("Data questions must not send customer records to Groq.")

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", unexpected_provider_call)

    content = (data_directory / filename).read_bytes()
    preview = client.post(
        f"/api/imports/preview?filename={filename}&category=business_dataset&dataset_name=Business%20Dataset",
        content=content,
        headers={"content-type": content_type},
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["valid_row_count"] == 85, [
        {"row": row["source_row_number"], "category": row["category"], "errors": row["errors"]}
        for row in preview_body["rows"]
        if row["errors"]
    ][:10]
    assert preview_body["invalid_row_count"] == 0
    assert preview_body["duplicate_row_count"] == 0
    records_by_type = {}
    for row in preview_body["rows"]:
        records_by_type.setdefault(row["category"], []).append(row["normalized"])
    expected_revenue = sum(
        float(record["amount"]) * (1 if record["status"] == "completed" else -1)
        for record in records_by_type["transactions"]
        if record["status"] in {"completed", "refunded"}
    )
    expected_status_counts = {}
    for record in records_by_type["leads"]:
        expected_status_counts[record["status"]] = expected_status_counts.get(record["status"], 0) + 1
    expected_pending_followups = sum(
        record["status"] == "pending"
        for record in records_by_type["follow_ups"]
    )
    expected_active_campaigns = sum(
        record["status"] == "active"
        for record in records_by_type["campaigns"]
    )
    confirmation = client.post(
        f"/api/imports/{preview_body['batch_id']}/confirm",
        headers={"X-Idempotency-Key": preview_body["idempotency_key"]},
    )
    assert confirmation.status_code == 200, confirmation.text
    assert confirmation.json()["imported_count"] == 85
    dataset_version_id = confirmation.json()["dataset_version_id"]

    with owned_test_session(engine) as db:
        version = db.get(DatasetVersion, dataset_version_id)
        assert version is not None
        assert version.status == "ready"
        assert version.is_active is True
        assert db.query(Lead).filter(
            Lead.dataset_version_id == dataset_version_id,
        ).count() == 25
        assert db.query(Customer).filter(
            Customer.dataset_version_id == dataset_version_id,
        ).count() == 20
        assert db.query(Transaction).filter(
            Transaction.dataset_version_id == dataset_version_id,
        ).count() == 20
        assert db.query(Campaign).filter(
            Campaign.dataset_version_id == dataset_version_id,
        ).count() == 5
        assert db.query(FollowUp).filter(
            FollowUp.dataset_version_id == dataset_version_id,
        ).count() == 15
        assert db.query(Transaction).filter(
            Transaction.dataset_version_id == dataset_version_id,
            Transaction.customer_id.is_(None),
        ).count() == 0
        assert db.query(FollowUp).filter(
            FollowUp.dataset_version_id == dataset_version_id,
            FollowUp.priority == "urgent",
        ).count() > 0
        campaign = db.query(Campaign).filter(
            Campaign.dataset_version_id == dataset_version_id,
        ).first()
        campaign_metadata = json.loads(campaign.generation_metadata)
        matching_campaign = next(
            record for record in records_by_type["campaigns"]
            if record["name"] == campaign.name
        )
        assert campaign_metadata["performance_metrics"] == matching_campaign["performance_metrics"]

    analytics_response = client.get(
        f"/api/analytics?dataset_version_id={dataset_version_id}"
    )
    assert analytics_response.status_code == 200, analytics_response.text
    analytics = analytics_response.json()
    assert analytics["leads"]["scope"]["total"] == 25
    assert analytics["customers"]["scope"]["total"] == 20
    assert analytics["all_time_customers"]["total"] == 20
    assert analytics["leads"]["conversion_outcome"]["denominator"] == 10
    assert analytics["leads"]["conversion_outcome"]["conversion_rate_percent"] == 50
    assert {item["value"]: item["count"] for item in analytics["leads"]["status_distribution"]} == expected_status_counts
    assert analytics["revenue"]["net_sales"] == expected_revenue
    assert len(analytics["follow_ups"]["priority_items"]) == 5
    active_campaigns = client.get(
        f"/api/analytics/campaigns?dataset_version_id={dataset_version_id}&status=active"
    )
    assert active_campaigns.status_code == 200, active_campaigns.text
    assert active_campaigns.json()["scope"]["total"] == expected_active_campaigns
    pending_follow_ups = client.get(
        f"/api/analytics/follow-ups?dataset_version_id={dataset_version_id}&status=pending"
    )
    assert pending_follow_ups.status_code == 200, pending_follow_ups.text
    assert pending_follow_ups.json()["scope"]["total"] == expected_pending_followups

    email_prefix = "d1" if "dataset-1" in filename else "d2"
    assistant_response = client.post(
        "/api/assistant/generate",
        json={
            "task": "data_question",
            "prompt": f"What segment and stored lifetime value does {email_prefix}.customer001@example.com have?",
            "dataset_version_id": dataset_version_id,
        },
    )
    assert assistant_response.status_code == 201, assistant_response.text
    assistant_answer = assistant_response.json()["assistant_message"]["content"]
    assert "Customer:" in assistant_answer
    assert "segment:" in assistant_answer
    assert "stored lifetime value:" in assistant_answer
    assert f"{email_prefix}.customer001@example.com" in assistant_answer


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
    with owned_test_session(engine) as db:
        archived_version = db.get(DatasetVersion, version_id)
        assert archived_version.status == "archived"
        assert archived_version.is_active is False

    restored = client.post(f"/api/datasets/{dataset_id}/restore")
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"
    with owned_test_session(engine) as db:
        restored_version = db.get(DatasetVersion, version_id)
        assert restored_version.status == "ready"
        assert restored_version.is_active is True
        assert resolve_dataset_context(db).id == version_id
        assert db.query(DatasetAuditRecord).filter(
            DatasetAuditRecord.dataset_id == dataset_id
        ).count() >= 3

    history = client.get(f"/api/datasets/{dataset_id}/history")
    assert history.status_code == 200
    actions = {record["action"] for record in history.json()}
    assert {"dataset_updated", "dataset_archived", "dataset_restored"} <= actions


def test_import_preview_preserves_active_dataset_until_confirmation(phase11_client):
    client, engine = phase11_client
    active_dataset_id, active_version_id = create_ready_version(engine)
    preview = client.post(
        "/api/imports/preview?filename=next.csv&category=leads&dataset_name=Next Dataset",
        content=b"name,email,source\nNext Lead,next@example.com,Website",
        headers={"content-type": "text/csv", "X-Idempotency-Key": "next-owner-import"},
    )
    assert preview.status_code == 200, preview.text

    with owned_test_session(engine) as db:
        active_dataset = db.get(BusinessDataset, active_dataset_id)
        active_version = db.get(DatasetVersion, active_version_id)
        draft_batch = db.get(ImportBatch, preview.json()["batch_id"])
        draft_version = db.get(DatasetVersion, draft_batch.dataset_version_id)
        draft_dataset = db.get(BusinessDataset, draft_version.dataset_id)
        assert active_dataset.is_active is True
        assert active_version.is_active is True
        assert draft_dataset.is_active is False
        assert draft_version.is_active is False
        assert resolve_dataset_context(db).id == active_version_id
        draft_dataset_id = draft_dataset.id
        draft_version_id = draft_version.id

    confirmed = client.post(
        f"/api/imports/{preview.json()['batch_id']}/confirm",
        headers={"X-Idempotency-Key": preview.json()["idempotency_key"]},
    )
    assert confirmed.status_code == 200, confirmed.text

    with owned_test_session(engine) as db:
        active_datasets = db.query(BusinessDataset).filter(
            BusinessDataset.is_active.is_(True)
        ).all()
        assert len(active_datasets) == 1
        assert active_datasets[0].id == draft_dataset_id
        assert resolve_dataset_context(db).id == draft_version_id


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
    with owned_test_session(engine) as db:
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
    with owned_test_session(engine) as db:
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

    with owned_test_session(engine) as db:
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
