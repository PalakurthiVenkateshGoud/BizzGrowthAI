from collections.abc import Generator
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


connect_args = (
    {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    migrations = {
        "engagement_score": "INTEGER NOT NULL DEFAULT 50",
        "conversion_probability": "FLOAT",
        "is_training_sample": "BOOLEAN NOT NULL DEFAULT 0",
    }
    with engine.begin() as connection:
        lead_columns = {
            column["name"]
            for column in inspect(engine).get_columns("leads")
        }
        for table_name in ("leads", "customers", "products"):
            columns = {
                column["name"]
                for column in inspect(engine).get_columns(table_name)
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
            column["name"] for column in inspect(engine).get_columns("follow_ups")
        }
        if "ai_generated" not in follow_up_columns:
            connection.execute(
                text("ALTER TABLE follow_ups ADD COLUMN ai_generated BOOLEAN NOT NULL DEFAULT 0")
            )
        conversation_columns = {
            column["name"] for column in inspect(engine).get_columns("conversations")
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
            column["name"] for column in inspect(engine).get_columns("campaigns")
        }
        if "generation_metadata" not in campaign_columns:
            connection.execute(
                text("ALTER TABLE campaigns ADD COLUMN generation_metadata TEXT")
            )
        for table_name in ("campaigns", "social_posts", "follow_ups", "conversations"):
            table_columns = {
                column["name"]
                for column in inspect(engine).get_columns(table_name)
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
