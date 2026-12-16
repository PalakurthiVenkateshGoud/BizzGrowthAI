import json
import hashlib
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.models import (
    BusinessDataset,
    Campaign,
    Customer,
    DatasetVersion,
    FollowUp,
    ImportBatch,
    SourceRow,
    UploadedFile,
    User,
    Lead,
    Product,
    Transaction,
)
from app.api.routes.imports import confirm_import
from app.services.analytics import AnalyticsFilters, analytics_snapshot
from app.services.import_files import parse_csv, parse_xlsx
from app.services.import_processing import validate_and_normalize_rows
from app.api.routes.imports import update_import_mapping
from app.schemas.imports import ImportMappingRequest
from app.services.ownership import set_authenticated_user_id


@pytest.fixture
def metadata_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'import-metadata.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def test_import_metadata_tables_and_relationships_round_trip(metadata_db):
    dataset = BusinessDataset(
        name="Approved Dataset",
        description="Isolated test dataset",
        is_active=True,
    )
    version = DatasetVersion(
        dataset=dataset,
        version_number=1,
        status="draft",
        is_active=True,
    )
    batch = ImportBatch(
        dataset_version=version,
        idempotency_key="stable-import-key-1",
        status="validated",
        summary_json='{"created":1,"updated":0,"rejected":0}',
    )
    metadata_db.add_all([
        dataset,
        version,
        batch,
    ])
    metadata_db.flush()

    first_file = UploadedFile(
        import_batch=batch,
        original_name="leads.csv",
        storage_key="random-preview-token/leads.csv",
        sha256="a" * 64,
        mime_type="text/csv",
        file_format="csv",
        file_size_bytes=120,
        status="validated",
    )
    second_file = UploadedFile(
        import_batch=batch,
        original_name="customers.xlsx",
        storage_key="random-preview-token/customers.xlsx",
        sha256="b" * 64,
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        file_format="xlsx",
        file_size_bytes=240,
        sheet_name="Customers",
        status="validated",
    )
    metadata_db.add_all([first_file, second_file])
    metadata_db.flush()

    source_row = SourceRow(
        dataset_version=version,
        import_batch=batch,
        uploaded_file=first_file,
        source_row_number=2,
        sheet_name=None,
        raw_json='{"name":"Source Lead","email":"lead@example.com"}',
        normalized_json='{"name":"Source Lead","email":"lead@example.com","status":"new"}',
        target_table="leads",
        target_record_id=42,
        status="imported",
    )
    metadata_db.add(source_row)
    metadata_db.commit()

    assert batch.dataset_version.dataset.name == "Approved Dataset"
    assert len(batch.files) == 2
    assert source_row.dataset_version.id == version.id
    assert source_row.import_batch.id == batch.id
    assert source_row.uploaded_file.id == first_file.id
    assert source_row.target_table == "leads"
    assert source_row.target_record_id == 42


def test_idempotency_key_prevents_duplicate_import_batches(metadata_db):
    dataset = BusinessDataset(name="Idempotency Dataset")
    version = DatasetVersion(
        dataset=dataset,
        version_number=1,
        status="draft",
    )
    metadata_db.add_all([dataset, version])
    metadata_db.flush()

    metadata_db.add(ImportBatch(
        dataset_version=version,
        idempotency_key="fixed-client-import-key",
        status="draft",
    ))
    metadata_db.commit()

    metadata_db.add(ImportBatch(
        dataset_version=version,
        idempotency_key="fixed-client-import-key",
        status="draft",
    ))
    with pytest.raises(IntegrityError):
        metadata_db.commit()


def test_dataset_versions_are_unique_per_dataset(metadata_db):
    dataset = BusinessDataset(name="Version Dataset")
    metadata_db.add(dataset)
    metadata_db.flush()

    metadata_db.add(DatasetVersion(
        dataset=dataset,
        version_number=1,
        status="draft",
    ))
    metadata_db.commit()

    metadata_db.add(DatasetVersion(
        dataset=dataset,
        version_number=1,
        status="draft",
    ))
    with pytest.raises(IntegrityError):
        metadata_db.commit()


def test_import_mapping_can_map_nonstandard_source_headers(metadata_db):
    report = validate_and_normalize_rows(
        db=metadata_db,
        category="leads",
        headers=["Person", "Contact", "Origin"],
        rows=[(2, {
            "Person": "Morgan Lee",
            "Contact": "morgan@example.com",
            "Origin": "Trade show",
        })],
        column_mapping={
            "name": "Person",
            "email": "Contact",
            "source": "Origin",
        },
    )

    assert report.missing_required_columns == ()
    assert report.valid_row_count == 1
    assert report.row_results[0].normalized == {
        "name": "Morgan Lee",
        "email": "morgan@example.com",
        "phone": None,
        "source": "Trade show",
        "status": "new",
        "engagement_score": 50,
        "is_demo": False,
    }


def test_import_mapping_endpoint_revalidates_and_persists_preview(metadata_db):
    dataset = BusinessDataset(name="Mapping Dataset", is_active=False)
    version = DatasetVersion(dataset=dataset, version_number=1, status="draft")
    batch = ImportBatch(
        dataset_version=version,
        idempotency_key="mapping-batch-key",
        status="validated",
        summary_json=json.dumps({"category": "leads", "mapped_columns": {}}),
    )
    uploaded = UploadedFile(
        import_batch=batch,
        original_name="contacts.csv",
        sha256="c" * 64,
        mime_type="text/csv",
        file_format="csv",
        file_size_bytes=80,
        status="validated",
    )
    metadata_db.add_all([dataset, version, batch, uploaded])
    metadata_db.flush()
    metadata_db.add(SourceRow(
        dataset_version=version,
        import_batch=batch,
        uploaded_file=uploaded,
        source_row_number=2,
        raw_json=json.dumps({
            "Person": "Riley Quinn",
            "Contact": "riley@example.com",
            "Origin": "Webinar",
        }),
        status="rejected",
    ))
    metadata_db.commit()

    preview = update_import_mapping(
        batch.id,
        ImportMappingRequest(mapped_columns={
            "name": "Person",
            "email": "Contact",
            "source": "Origin",
        }),
        metadata_db,
    )

    assert preview.valid_row_count == 1
    assert preview.missing_required_columns == []
    source_row = metadata_db.query(SourceRow).one()
    assert source_row.status == "validated"
    assert json.loads(source_row.normalized_json or "{}")["email"] == "riley@example.com"


@pytest.mark.parametrize("filename", ["sample-leads.csv", "sample-leads.xlsx"])
def test_bundled_sample_file_imports_and_populates_dashboard(metadata_db, filename):
    project_root = Path(__file__).resolve().parents[2]
    sample_path = project_root / "frontend" / "public" / "samples" / filename
    content = sample_path.read_bytes()
    if filename.endswith(".csv"):
        headers, rows = parse_csv(content)
    else:
        _sheet_name, headers, rows = parse_xlsx(content)

    metadata_db.add(User(
        id=1,
        email="sample-import@example.com",
        password_hash="unused",
        display_name="Sample Import",
    ))
    metadata_db.commit()
    set_authenticated_user_id(metadata_db, 1)
    report = validate_and_normalize_rows(
        db=metadata_db,
        category="leads",
        headers=headers,
        rows=rows,
    )
    assert report.valid_row_count == 5
    assert report.invalid_row_count == 0
    assert report.duplicate_row_count == 0


    dataset = BusinessDataset(name=f"Sample Leads {filename}", is_active=False)
    version = DatasetVersion(dataset=dataset, version_number=1, status="draft")
    batch = ImportBatch(
        dataset_version=version,
        idempotency_key=hashlib.sha256(filename.encode()).hexdigest(),
        status="validated",
        summary_json=json.dumps({"category": "leads", "append_to_active": False}),
    )
    uploaded = UploadedFile(
        import_batch=batch,
        original_name=filename,
        sha256=hashlib.sha256(content).hexdigest(),
        mime_type=(
            "text/csv" if filename.endswith(".csv")
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        file_format=sample_path.suffix.lstrip("."),
        file_size_bytes=len(content),
        status="validated",
    )
    metadata_db.add_all([dataset, version, batch, uploaded])
    metadata_db.flush()
    for row in report.row_results:
        metadata_db.add(SourceRow(
            dataset_version=version,
            import_batch=batch,
            uploaded_file=uploaded,
            source_row_number=row.source_row_number,
            raw_json=json.dumps(row.raw),
            normalized_json=json.dumps(row.normalized),
            target_table="leads",
            status="validated",
            error_json=json.dumps({
                "errors": list(row.errors),
                "warnings": list(row.warnings),
                "duplicate_kind": row.duplicate_kind,
            }),
        ))
    metadata_db.commit()

    confirmation = confirm_import(batch.id, None, metadata_db)
    dashboard = analytics_snapshot(
        metadata_db,
        AnalyticsFilters(dataset_version_id=confirmation.dataset_version_id),
    )

    assert confirmation.imported_count == 5
    assert dashboard["leads"]["scope"]["total"] == 5
    assert metadata_db.query(BusinessDataset).filter_by(
        id=confirmation.dataset_id,
        is_active=True,
    ).count() == 1
    assert metadata_db.query(Lead).filter(
        Lead.dataset_version_id == confirmation.dataset_version_id,
    ).count() == 5


def test_confirm_import_imports_valid_rows_and_skips_invalid_and_duplicate_rows(metadata_db):
    metadata_db.add(User(
        id=1,
        email="partial-import@example.com",
        password_hash="unused",
        display_name="Partial Import",
    ))
    metadata_db.commit()
    set_authenticated_user_id(metadata_db, 1)

    dataset = BusinessDataset(name="Partial Import Dataset", is_active=False)
    version = DatasetVersion(dataset=dataset, version_number=1, status="draft")
    batch = ImportBatch(
        dataset_version=version,
        idempotency_key="partial-import-batch",
        status="validated",
        summary_json=json.dumps({"category": "leads", "append_to_active": False}),
    )
    uploaded = UploadedFile(
        import_batch=batch,
        original_name="mixed-leads.csv",
        sha256="e" * 64,
        mime_type="text/csv",
        file_format="csv",
        file_size_bytes=120,
        status="validated",
    )
    metadata_db.add_all([dataset, version, batch, uploaded])
    metadata_db.flush()

    rows = [
        SourceRow(
            dataset_version=version,
            import_batch=batch,
            uploaded_file=uploaded,
            source_row_number=2,
            raw_json='{"name":"Valid Lead"}',
            normalized_json=json.dumps({
                "name": "Valid Lead",
                "email": "valid@example.com",
                "phone": None,
                "source": "Website",
                "status": "new",
                "engagement_score": 50,
                "is_demo": False,
            }),
            target_table="leads",
            status="validated",
            error_json="{}",
        ),
        SourceRow(
            dataset_version=version,
            import_batch=batch,
            uploaded_file=uploaded,
            source_row_number=3,
            raw_json='{"name":"Invalid Lead"}',
            normalized_json=None,
            target_table=None,
            status="rejected",
            error_json=json.dumps({"errors": ["Invalid email"]}),
        ),
        SourceRow(
            dataset_version=version,
            import_batch=batch,
            uploaded_file=uploaded,
            source_row_number=4,
            raw_json='{"name":"Duplicate Lead"}',
            normalized_json=json.dumps({
                "name": "Duplicate Lead",
                "email": "valid@example.com",
                "phone": None,
                "source": "Website",
                "status": "new",
                "engagement_score": 50,
                "is_demo": False,
            }),
            target_table="leads",
            status="skipped",
            error_json=json.dumps({"duplicate_kind": "duplicate_in_file"}),
        ),
    ]
    metadata_db.add_all(rows)
    metadata_db.commit()

    confirmation = confirm_import(batch.id, None, metadata_db)

    assert confirmation.imported_count == 1
    assert confirmation.rejected_count == 1
    assert confirmation.duplicate_count == 1
    assert metadata_db.query(Lead).filter_by(dataset_version_id=version.id).count() == 1
    assert [row.status for row in metadata_db.query(SourceRow).order_by(SourceRow.source_row_number)] == [
        "imported", "rejected", "skipped",
    ]


def test_business_dataset_import_supports_template_headers_and_products(metadata_db):
    metadata_db.add(User(
        id=1,
        email="business-import@example.com",
        password_hash="unused",
        display_name="Business Import",
    ))
    metadata_db.commit()
    set_authenticated_user_id(metadata_db, 1)

    headers = [
        "record_type", "name", "email", "phone", "source", "lead_status",
        "engagement_score", "segment", "lifetime_value", "sentiment",
        "category", "description", "price", "in_stock", "reference",
        "customer_email", "amount", "currency", "transaction_status",
        "occurred_at", "objective", "platform", "campaign_status", "budget",
        "content", "target_audience", "audience_customer_emails",
        "audience_lead_emails", "approved", "lead_email", "due_at",
        "follow_up_status", "channel", "message", "priority",
    ]

    def make_row(**values):
        return {header: values.get(header, "") for header in headers}

    excel_due_date = str((datetime(2026, 10, 22) - datetime(1899, 12, 30)).days)
    rows = [
        (2, make_row(record_type="lead", name="Jamie Rao", email="jamie.lead@example.com", source="Referral", lead_status="interested", engagement_score=74)),
        (3, make_row(record_type="customer", name="Priya Nair", email="priya.customer@example.com", segment="Loyal", lifetime_value=12000, sentiment="positive")),
        (4, make_row(record_type="product", name="Growth Planner", category="Planning", description="Quarterly planning workbook", price=1499, in_stock=True)),
        (5, make_row(record_type="transaction", name="", reference="BG-001", customer_email="priya.customer@example.com", amount=1499, currency="INR", transaction_status="completed", occurred_at="2026-10-21")),
        (6, make_row(record_type="campaign", name="Autumn Planning", objective="Awareness", platform="Email", campaign_status="draft", budget=3000, content="Planning tips for growing teams", target_audience="Small business owners", audience_customer_emails="priya.customer@example.com", approved=False)),
        (7, make_row(record_type="follow_up", lead_email="jamie.lead@example.com", due_at=excel_due_date, follow_up_status="completed", channel="email", message="Share the planning guide", priority="medium")),
    ]

    report = validate_and_normalize_rows(
        db=metadata_db,
        category="business_dataset",
        headers=headers,
        rows=rows,
    )

    assert report.valid_row_count == 6, [
        (result.category, result.raw.get("record_type"), result.errors)
        for result in report.row_results if result.errors
    ]
    assert report.invalid_row_count == 0
    assert report.duplicate_row_count == 0
    normalized_by_category = {row.category: row.normalized for row in report.row_results}
    assert normalized_by_category["products"]["price"] == 1499.0
    assert normalized_by_category["transactions"]["customer_email"] == "priya.customer@example.com"
    assert "performance_metrics" not in normalized_by_category["campaigns"]
    assert normalized_by_category["follow_ups"]["priority"] == "medium"
    assert normalized_by_category["follow_ups"]["due_at"].startswith("2026-10-22")


def test_csv_import_ignores_empty_template_rows():
    headers = ["record_type", "name", "email", "source"]
    content = (
        ",".join(headers)
        + "\r\n\r\nlead,Jamie Rao,jamie.lead@example.com,Referral\r\n"
        + "\r\n"
    ).encode()

    parsed_headers, rows = parse_csv(content)

    assert parsed_headers == headers
    assert len(rows) == 1
    assert rows[0][0] == 3
    assert rows[0][1]["email"] == "jamie.lead@example.com"


def test_bizzgrowth_sample_workbook_imports_and_populates_dashboard(metadata_db):
    project_root = Path(__file__).resolve().parents[2]
    workbook_path = project_root / "test-data" / "bizzgrowth-business-sample.xlsx"
    content = workbook_path.read_bytes()
    sheet_name, headers, rows = parse_xlsx(content)

    metadata_db.add(User(
        id=1,
        email="sample-business-import@example.com",
        password_hash="unused",
        display_name="Sample Business Import",
    ))
    metadata_db.commit()
    set_authenticated_user_id(metadata_db, 1)
    report = validate_and_normalize_rows(
        db=metadata_db,
        category="business_dataset",
        headers=headers,
        rows=rows,
    )

    assert sheet_name == "Business_Data"
    assert len(headers) == 35
    assert report.valid_row_count == 95, [
        (result.source_row_number, result.category, result.raw.get("record_type"), result.errors)
        for result in report.row_results if result.errors
    ][:35]
    assert report.invalid_row_count == 0
    assert report.duplicate_row_count == 0
    expected_counts = {
        "leads": 20,
        "customers": 15,
        "products": 10,
        "transactions": 30,
        "campaigns": 5,
        "follow_ups": 15,
    }
    counts = {}
    for result in report.row_results:
        counts[result.category] = counts.get(result.category, 0) + 1
    assert counts == expected_counts
    normalized_by_category = {}
    for result in report.row_results:
        normalized_by_category.setdefault(result.category, []).append(result.normalized)
    expected_revenue = sum(
        float(transaction["amount"])
        * (1 if transaction["status"] == "completed" else -1)
        for transaction in normalized_by_category["transactions"]
        if transaction["status"] in {"completed", "refunded"}
    )
    assert expected_revenue == 75675

    dataset = BusinessDataset(name="Client Sample Data", is_active=False)
    version = DatasetVersion(dataset=dataset, version_number=1, status="draft")
    batch = ImportBatch(
        dataset_version=version,
        idempotency_key=hashlib.sha256(content).hexdigest(),
        status="validated",
        summary_json=json.dumps({"category": "business_dataset", "append_to_active": False}),
    )
    uploaded = UploadedFile(
        import_batch=batch,
        original_name=workbook_path.name,
        sha256=hashlib.sha256(content).hexdigest(),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        file_format="xlsx",
        file_size_bytes=len(content),
        sheet_name=sheet_name,
        status="validated",
    )
    metadata_db.add_all([dataset, version, batch, uploaded])
    metadata_db.flush()
    for result in report.row_results:
        metadata_db.add(SourceRow(
            dataset_version=version,
            import_batch=batch,
            uploaded_file=uploaded,
            source_row_number=result.source_row_number,
            raw_json=json.dumps(result.raw, ensure_ascii=False),
            normalized_json=json.dumps(result.normalized, ensure_ascii=False),
            target_table=result.category,
            status="validated",
            error_json=json.dumps({
                "errors": list(result.errors),
                "warnings": list(result.warnings),
                "duplicate_kind": result.duplicate_kind,
            }),
        ))
    metadata_db.commit()

    confirmation = confirm_import(batch.id, None, metadata_db)
    dashboard = analytics_snapshot(
        metadata_db,
        AnalyticsFilters(dataset_version_id=confirmation.dataset_version_id),
    )

    assert confirmation.imported_count == 95
    assert metadata_db.query(Lead).filter_by(dataset_version_id=version.id).count() == 20
    assert metadata_db.query(Customer).filter_by(dataset_version_id=version.id).count() == 15
    assert metadata_db.query(Product).filter_by(dataset_version_id=version.id).count() == 10
    assert metadata_db.query(Transaction).filter_by(dataset_version_id=version.id).count() == 30
    assert metadata_db.query(Campaign).filter_by(dataset_version_id=version.id).count() == 5
    assert metadata_db.query(FollowUp).filter_by(dataset_version_id=version.id).count() == 15
    assert metadata_db.query(Transaction).filter(
        Transaction.dataset_version_id == version.id,
        Transaction.customer_id.is_(None),
    ).count() == 0
    assert all(
        (follow_up.lead_id is None) != (follow_up.customer_id is None)
        for follow_up in metadata_db.query(FollowUp).filter_by(
            dataset_version_id=version.id,
        ).all()
    )
    assert all(
        (audience := json.loads(campaign.generation_metadata or "{}"))
        and (
            audience.get("audience_customer_ids")
            or audience.get("audience_lead_ids")
        )
        for campaign in metadata_db.query(Campaign).filter_by(
            dataset_version_id=version.id,
        ).all()
    )
    assert dashboard["leads"]["scope"]["total"] == 20
    assert dashboard["customers"]["scope"]["total"] == 15
    assert dashboard["revenue"]["net_sales"] == expected_revenue


def test_source_rows_keep_files_and_records_separate_across_datasets(metadata_db):
    first_dataset = BusinessDataset(name="Dataset A")
    second_dataset = BusinessDataset(name="Dataset B")
    metadata_db.add_all([first_dataset, second_dataset])
    metadata_db.flush()

    first_version = DatasetVersion(
        dataset=first_dataset,
        version_number=1,
        status="ready",
        is_active=True,
    )
    second_version = DatasetVersion(
        dataset=second_dataset,
        version_number=1,
        status="ready",
        is_active=True,
    )
    metadata_db.add_all([first_version, second_version])
    metadata_db.flush()

    first_batch = ImportBatch(
        dataset_version=first_version,
        idempotency_key="dataset-a-batch",
        status="completed",
    )
    second_batch = ImportBatch(
        dataset_version=second_version,
        idempotency_key="dataset-b-batch",
        status="completed",
    )
    metadata_db.add_all([first_batch, second_batch])
    metadata_db.flush()

    first_file = UploadedFile(
        import_batch=first_batch,
        original_name="a.csv",
        storage_key="opaque-a",
        sha256="c" * 64,
        mime_type="text/csv",
        file_format="csv",
        file_size_bytes=100,
        status="imported",
    )
    second_file = UploadedFile(
        import_batch=second_batch,
        original_name="b.csv",
        storage_key="opaque-b",
        sha256="d" * 64,
        mime_type="text/csv",
        file_format="csv",
        file_size_bytes=100,
        status="imported",
    )
    metadata_db.add_all([first_file, second_file])
    metadata_db.flush()

    metadata_db.add_all([
        SourceRow(
            dataset_version=first_version,
            import_batch=first_batch,
            uploaded_file=first_file,
            source_row_number=1,
            raw_json='{"name":"A"}',
            target_table="leads",
            target_record_id=101,
            status="imported",
        ),
        SourceRow(
            dataset_version=second_version,
            import_batch=second_batch,
            uploaded_file=second_file,
            source_row_number=1,
            raw_json='{"name":"B"}',
            target_table="leads",
            target_record_id=101,
            status="imported",
        ),
    ])
    metadata_db.commit()

    rows = metadata_db.query(SourceRow).order_by(SourceRow.id).all()
    assert rows[0].dataset_version.dataset.name == "Dataset A"
    assert rows[1].dataset_version.dataset.name == "Dataset B"
    assert rows[0].target_record_id == rows[1].target_record_id
    assert rows[0].uploaded_file.original_name == "a.csv"
    assert rows[1].uploaded_file.original_name == "b.csv"


def test_uploaded_file_metadata_contains_no_file_content_column(metadata_db):
    engine = metadata_db.get_bind()
    columns = {column["name"] for column in inspect(engine).get_columns("uploaded_files")}

    assert "content" not in columns
    assert "file_bytes" not in columns
    assert "data" not in columns
    assert {"storage_key", "sha256", "file_size_bytes"} <= columns


def test_existing_business_table_is_preserved_when_metadata_tables_are_added(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE legacy_marker (id INTEGER PRIMARY KEY, value TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO legacy_marker (value) VALUES ('preserved')"
        )

    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    assert "legacy_marker" in inspector.get_table_names()
    assert "business_datasets" in inspector.get_table_names()
    assert "dataset_versions" in inspector.get_table_names()
    assert "import_batches" in inspector.get_table_names()
    assert "uploaded_files" in inspector.get_table_names()
    assert "source_rows" in inspector.get_table_names()

    with engine.connect() as connection:
        value = connection.exec_driver_sql(
            "SELECT value FROM legacy_marker"
        ).scalar_one()
    assert value == "preserved"
