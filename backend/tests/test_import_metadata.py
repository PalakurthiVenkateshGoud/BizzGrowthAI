import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import Base
from app.models import (
    BusinessDataset,
    DatasetVersion,
    ImportBatch,
    SourceRow,
    UploadedFile,
)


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
