from collections.abc import Generator
from contextlib import contextmanager
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


connect_args = (
    {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


OWNED_TABLES = (
    "leads",
    "customers",
    "products",
    "transactions",
    "campaigns",
    "campaign_images",
    "social_posts",
    "social_post_images",
    "follow_ups",
    "conversations",
    "business_settings",
    "business_datasets",
    "dataset_versions",
    "import_batches",
    "uploaded_files",
    "source_rows",
    "dataset_audit_records",
    "ml_workflows",
)

# Dedicated PostgreSQL advisory-lock key for the registration-proof schema.
_REGISTRATION_PROOF_MIGRATION_LOCK_KEY = 824_649_102_091_337_001


@contextmanager
def _registration_proof_migration_transaction(
    db_engine: Engine,
) -> Generator[Connection, None, None]:
    """Serialize proof-schema upgrades while keeping SQLite usable in tests."""
    with db_engine.connect() as connection:
        if db_engine.dialect.name == "sqlite":
            # SQLite has no advisory locks. BEGIN IMMEDIATE obtains the write
            # reservation before inspecting the schema, serializing startup
            # migrations across connections to the same database file.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            return

        with connection.begin():
            if db_engine.dialect.name == "postgresql":
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": _REGISTRATION_PROOF_MIGRATION_LOCK_KEY},
                )
            yield connection


def _migrate_registration_proof_columns(db_engine: Engine) -> None:
    # Inspect only after taking the lock; otherwise two processes can both see
    # a missing column and race to execute the same ALTER TABLE statement.
    with _registration_proof_migration_transaction(db_engine) as connection:
        pending_columns = {
            column["name"]
            for column in inspect(connection).get_columns("pending_registrations")
        }
        if "verified_at" not in pending_columns:
            connection.execute(text(
                "ALTER TABLE pending_registrations ADD COLUMN verified_at TIMESTAMP"
            ))
        if "verification_token_hash" not in pending_columns:
            connection.execute(text(
                "ALTER TABLE pending_registrations ADD COLUMN verification_token_hash VARCHAR(64)"
            ))
        if "verification_expires_at" not in pending_columns:
            connection.execute(text(
                "ALTER TABLE pending_registrations ADD COLUMN verification_expires_at TIMESTAMP"
            ))
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_pending_registrations_verification_token_hash "
            "ON pending_registrations (verification_token_hash)"
        ))


def _migrate_ownership_columns(bind: Engine) -> None:
    with bind.begin() as connection:
        inspector = inspect(connection)
        for table_name in OWNED_TABLES:
            columns = {
                column["name"]
                for column in inspector.get_columns(table_name)
            }
            if "owner_id" not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE {table_name} "
                        "ADD COLUMN owner_id INTEGER REFERENCES users(id)"
                    )
                )
            connection.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS ix_{table_name}_owner_id "
                    f"ON {table_name}(owner_id)"
                )
            )


def init_db(bind: Engine | None = None) -> None:
    db_engine = bind or engine
    Base.metadata.create_all(bind=db_engine)
    _migrate_ownership_columns(db_engine)
    _migrate_registration_proof_columns(db_engine)
    migrations = {
        "engagement_score": "INTEGER NOT NULL DEFAULT 50",
        "conversion_probability": "FLOAT",
        "is_training_sample": "BOOLEAN NOT NULL DEFAULT 0",
    }
    with db_engine.begin() as connection:
        lead_columns = {
            column["name"]
            for column in inspect(db_engine).get_columns("leads")
        }
        dataset_columns = {
            column["name"]
            for column in inspect(db_engine).get_columns("business_datasets")
        }
        if "is_demo" not in dataset_columns:
            connection.execute(
                text(
                    "ALTER TABLE business_datasets "
                    "ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"
                )
            )
        for table_name in ("leads", "customers", "products", "transactions"):
            columns = {
                column["name"]
                for column in inspect(db_engine).get_columns(table_name)
            }
            for column_name in ("dataset_version_id", "source_row_id"):
                if column_name not in columns:
                    connection.execute(
                        text(
                            f"ALTER TABLE {table_name} "
                            f"ADD COLUMN {column_name} INTEGER"
                        )
                    )
                connection.execute(
                    text(
                        f"CREATE INDEX IF NOT EXISTS ix_{table_name}_{column_name} "
                        f"ON {table_name}({column_name})"
                    )
                )
        transaction_columns = {
            column["name"]
            for column in inspect(db_engine).get_columns("transactions")
        }
        if "is_demo" not in transaction_columns:
            connection.execute(
                text(
                    "ALTER TABLE transactions "
                    "ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"
                )
            )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_import_batches_status "
                "ON import_batches(status)"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_uploaded_files_status "
                "ON uploaded_files(status)"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_source_rows_status "
                "ON source_rows(status)"
            )
        )
        for column, definition in migrations.items():
            if column not in lead_columns:
                connection.execute(
                    text(f"ALTER TABLE leads ADD COLUMN {column} {definition}")
                )
        follow_up_columns = {
            column["name"] for column in inspect(db_engine).get_columns("follow_ups")
        }
        if "ai_generated" not in follow_up_columns:
            connection.execute(
                text("ALTER TABLE follow_ups ADD COLUMN ai_generated BOOLEAN NOT NULL DEFAULT 0")
            )
        if "priority" not in follow_up_columns:
            connection.execute(
                text("ALTER TABLE follow_ups ADD COLUMN priority VARCHAR(20) NOT NULL DEFAULT 'normal'")
            )
        conversation_columns = {
            column["name"] for column in inspect(db_engine).get_columns("conversations")
        }
        conversation_migrations = {
            "thread_id": "VARCHAR(36)",
            "generation_metadata": "TEXT",
            "is_ai_generated": "BOOLEAN NOT NULL DEFAULT 0",
        }
        for column, definition in conversation_migrations.items():
            if column not in conversation_columns:
                connection.execute(
                    text(f"ALTER TABLE conversations ADD COLUMN {column} {definition}")
                )
        campaign_columns = {
            column["name"] for column in inspect(db_engine).get_columns("campaigns")
        }
        if "generation_metadata" not in campaign_columns:
            connection.execute(
                text("ALTER TABLE campaigns ADD COLUMN generation_metadata TEXT")
            )
        for table_name in ("campaigns", "social_posts", "follow_ups", "conversations"):
            table_columns = {
                column["name"]
                for column in inspect(db_engine).get_columns(table_name)
            }
            if "dataset_version_id" not in table_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE {table_name} "
                        "ADD COLUMN dataset_version_id INTEGER"
                    )
                )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_conversations_thread_id "
                "ON conversations (thread_id)"
            )
        )


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
