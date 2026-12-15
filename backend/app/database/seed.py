from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import json
from math import ceil
from pathlib import Path

from sqlalchemy import create_engine, func
from sqlalchemy.orm import Session, sessionmaker

from app.database.connection import Base
from app.models import (
    BusinessSetting,
    BusinessDataset,
    Campaign,
    Conversation,
    Customer,
    DatasetAuditRecord,
    DatasetVersion,
    FollowUp,
    ImportBatch,
    Lead,
    Product,
    SourceRow,
    Transaction,
    UploadedFile,
)
from app.services.import_files import parse_csv
from app.services.import_processing import (
    ImportRowResult,
    validate_and_normalize_rows,
)


_DEMO_DATASET_PATH = (
    Path(__file__).resolve().parents[3]
    / "test-data"
    / "business-dataset-1.csv"
)
_DEMO_DATASET_NAME = "Demo Business Dataset"
_DEMO_DATASET_VERSION = 1
_DEMO_RECORD_COUNTS = {
    "leads": 25,
    "customers": 20,
    "transactions": 20,
    "campaigns": 5,
    "follow_ups": 15,
}
_DEMO_DASHBOARD_TARGETS = {
    "leads": 15045,
    "customers": 8420,
    "campaigns": 7,
}
_DEMO_DASHBOARD_ACTION = "demo_dashboard_data_seeded"
_DEMO_MIN_REVENUE = Decimal("40000.00")
_DEMO_MIN_PENDING_FOLLOW_UPS = 125


def seed_database(db: Session) -> dict[str, int]:
    created = 0

    demo_leads = [
        ("Demo Rahul Sharma", "demo.rahul@example.com", "Instagram", 78),
        ("Demo Priya Reddy", "demo.priya@example.com", "Website", 88),
        ("Demo Arjun Kumar", "demo.arjun@example.com", "Referral", 63),
        ("Demo Sneha Patel", "demo.sneha@example.com", "Facebook", 36),
    ]
    for name, email, source, engagement_score in demo_leads:
        existing_lead = db.query(Lead).filter(Lead.email == email).first()
        if not existing_lead:
            db.add(Lead(name=name, email=email, source=source,
                        status="new", engagement_score=engagement_score,
                        score=0, classification="Cold", is_demo=True))
            created += 1
        elif existing_lead.conversion_probability is None:
            existing_lead.engagement_score = engagement_score
            existing_lead.score = 0
            existing_lead.classification = "Cold"

    training_outcomes = [
        ("converted", 92, "Website"),
        ("converted", 81, "Instagram"),
        ("converted", 76, "Referral"),
        ("converted", 88, "Google Ads"),
        ("converted", 69, "Website"),
        ("converted", 95, "Facebook"),
        ("converted", 73, "Instagram"),
        ("converted", 84, "Referral"),
        ("converted", 66, "Google Ads"),
        ("converted", 79, "Website"),
        ("converted", 90, "Facebook"),
        ("converted", 71, "Instagram"),
        ("lost", 18, "Website"),
        ("lost", 32, "Instagram"),
        ("lost", 44, "Referral"),
        ("lost", 25, "Google Ads"),
        ("lost", 39, "Facebook"),
        ("lost", 12, "Website"),
        ("lost", 48, "Instagram"),
        ("lost", 29, "Referral"),
        ("lost", 41, "Google Ads"),
        ("lost", 21, "Facebook"),
        ("lost", 35, "Website"),
        ("lost", 15, "Instagram"),
    ]
    for index, (outcome, engagement_score, source) in enumerate(training_outcomes, start=1):
        email = f"demo.training.{index:02d}@example.com"
        if not db.query(Lead).filter(Lead.email == email).first():
            db.add(Lead(
                name=f"Demo Training Lead {index:02d}",
                email=email,
                source=source,
                status=outcome,
                engagement_score=engagement_score,
                score=0,
                classification="Cold",
                is_demo=True,
                is_training_sample=True,
            ))
            created += 1

    if not db.query(Customer).filter(Customer.email == "demo.customer@example.com").first():
        db.add(Customer(name="Demo Customer", email="demo.customer@example.com",
                        segment="Engaged", lifetime_value=48500,
                        sentiment="Positive", is_demo=True))
        created += 1

    if not db.query(Product).filter(Product.name == "Demo Growth Package").first():
        db.add(Product(name="Demo Growth Package", category="Marketing",
                       description="Illustrative bundled service for demo use only.",
                       price=24999, in_stock=True, is_demo=True))
        created += 1

    if not db.query(Campaign).filter(Campaign.name == "Demo Festival Launch").first():
        db.add(Campaign(name="Demo Festival Launch", objective="Increase awareness",
                        platform="Instagram", status="draft", budget=25000,
                        content="Demo campaign copy requiring owner approval.",
                        approved=False, is_demo=True))
        created += 1

    lead = db.query(Lead).filter(Lead.email == "demo.rahul@example.com").first()
    if lead and not db.query(FollowUp).filter(FollowUp.lead_id == lead.id).first():
        db.add(FollowUp(lead_id=lead.id, due_at=datetime.utcnow() + timedelta(days=1),
                        status="pending", channel="email",
                        message="Demo follow-up reminder; send only after approval.",
                        is_demo=True))
        created += 1

    if not db.query(Conversation).filter(Conversation.title == "Demo Assistant Chat").first():
        db.add(Conversation(title="Demo Assistant Chat", role="assistant",
                            content="Hello! This is demo conversation data.",
                            is_demo=True))
        created += 1

    demo_settings = {
        "business_name": "Demo BizzGrowth Business",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
    }
    for key, value in demo_settings.items():
        if not db.query(BusinessSetting).filter(BusinessSetting.key == key).first():
            db.add(BusinessSetting(key=key, value=value, is_demo=True))
            created += 1

    db.commit()
    return {"created": created}


def _validate_demo_dataset() -> tuple[bytes, dict[int, ImportRowResult]]:
    if not _DEMO_DATASET_PATH.is_file():
        raise FileNotFoundError(
            f"Bundled demo dataset is missing: {_DEMO_DATASET_PATH}"
        )
    content = _DEMO_DATASET_PATH.read_bytes()
    headers, rows = parse_csv(content)
    validation_engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(validation_engine)
        with Session(validation_engine) as validation_db:
            report = validate_and_normalize_rows(
                db=validation_db,
                category="business_dataset",
                headers=headers,
                rows=rows,
            )
    finally:
        validation_engine.dispose()

    counts = Counter(result.category for result in report.row_results)
    if (
        report.invalid_row_count
        or report.duplicate_row_count
        or dict(counts) != _DEMO_RECORD_COUNTS
    ):
        raise ValueError(
            "Bundled demo dataset failed validation against its expected "
            "record counts."
        )
    return content, {row.source_row_number: row for row in report.row_results}


def _check_demo_dataset_collisions(
    db: Session,
    *,
    owner_id: int,
    rows: dict[int, ImportRowResult],
) -> None:
    customer_emails = {
        str(row.normalized["email"]).casefold()
        for row in rows.values()
        if row.category == "customers" and row.normalized is not None
    }
    lead_emails = {
        str(row.normalized["email"]).casefold()
        for row in rows.values()
        if row.category == "leads" and row.normalized is not None
    }
    customer_exists = (
        db.query(Customer.id)
        .filter(
            Customer.owner_id == owner_id,
            Customer.is_demo.is_(False),
            func.lower(Customer.email).in_(customer_emails),
        )
        .first()
    )
    lead_exists = (
        db.query(Lead.id)
        .filter(
            Lead.owner_id == owner_id,
            Lead.is_demo.is_(False),
            Lead.is_training_sample.is_(False),
            func.lower(Lead.email).in_(lead_emails),
        )
        .first()
    )
    if customer_exists or lead_exists:
        raise ValueError(
            "The bundled demo dataset matches existing account contacts; "
            "seeding was stopped to avoid duplicate records."
        )


def _existing_demo_version(
    db: Session,
    dataset: BusinessDataset,
) -> DatasetVersion:
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.desc())
        .all()
    )
    if len(versions) != 1 or versions[0].version_number != _DEMO_DATASET_VERSION:
        raise RuntimeError("The existing demo dataset has an unexpected version layout.")
    version = versions[0]
    seeded = (
        db.query(DatasetAuditRecord.id)
        .filter(
            DatasetAuditRecord.dataset_id == dataset.id,
            DatasetAuditRecord.action == "demo_dataset_seeded",
        )
        .first()
    )
    if version.status != "ready" or seeded is None:
        raise RuntimeError("The existing demo dataset is incomplete.")
    return version


def _populate_demo_dashboard_data(
    db: Session,
    *,
    owner_id: int,
    dataset: BusinessDataset,
    version: DatasetVersion,
) -> int:
    seeded = (
        db.query(DatasetAuditRecord.id)
        .filter(
            DatasetAuditRecord.dataset_id == dataset.id,
            DatasetAuditRecord.action == _DEMO_DASHBOARD_ACTION,
        )
        .first()
    )
    if seeded is not None:
        return 0

    now = datetime.utcnow()
    created = 0

    lead_count = db.query(Lead.id).filter(
        Lead.dataset_version_id == version.id,
    ).count()
    missing_leads = max(0, _DEMO_DASHBOARD_TARGETS["leads"] - lead_count)
    if missing_leads:
        first_names = (
            "Avery", "Jordan", "Taylor", "Morgan", "Riley", "Casey",
            "Quinn", "Cameron", "Reese", "Parker", "Drew", "Skyler",
        )
        last_names = (
            "Brooks", "Bennett", "Carter", "Diaz", "Ellis", "Foster",
            "Garcia", "Hayes", "Kim", "Lopez", "Miller", "Nguyen",
        )
        sources = ("LinkedIn", "Partner", "Referral", "Trade Show", "Website")
        generated_leads = []
        converted_count = round(missing_leads * 4000 / 15020)
        lost_count = round(missing_leads * 6000 / 15020)
        for index in range(1, missing_leads + 1):
            if index <= converted_count:
                status = "converted"
            elif index <= converted_count + lost_count:
                status = "lost"
            else:
                open_index = index - converted_count - lost_count
                open_count = missing_leads - converted_count - lost_count
                status = ("new", "contacted", "interested")[
                    min(2, (open_index - 1) * 3 // max(1, open_count))
                ]
            generated_leads.append(Lead(
                name=(
                    f"{first_names[(index - 1) % len(first_names)]} "
                    f"{last_names[(index - 1) % len(last_names)]} "
                    f"{index:05d}"
                ),
                email=f"demo.scale.lead.{index:05d}@example.com",
                source=sources[(index - 1) % len(sources)],
                status=status,
                engagement_score=(index * 37) % 101,
                created_at=now - timedelta(
                    days=(index - 1) % 28,
                    seconds=(index * 7919) % 86400,
                ),
                owner_id=owner_id,
                dataset_version_id=version.id,
                is_demo=False,
                is_training_sample=False,
            ))
        db.add_all(generated_leads)
        created += len(generated_leads)
        db.flush()

    customer_count = db.query(Customer.id).filter(
        Customer.dataset_version_id == version.id,
    ).count()
    missing_customers = max(
        0,
        _DEMO_DASHBOARD_TARGETS["customers"] - customer_count,
    )
    if missing_customers:
        first_names = (
            "Avery", "Jordan", "Taylor", "Morgan", "Riley", "Casey",
            "Quinn", "Cameron", "Reese", "Parker", "Drew", "Skyler",
        )
        last_names = (
            "Brooks", "Bennett", "Carter", "Diaz", "Ellis", "Foster",
            "Garcia", "Hayes", "Kim", "Lopez", "Miller", "Nguyen",
        )
        segments = ("New", "Core", "Loyal", "Growth", "At Risk")
        sentiments = ("Positive", "Neutral", "Negative")
        generated_customers = [
            Customer(
                name=(
                    f"{first_names[(index - 1) % len(first_names)]} "
                    f"{last_names[(index * 5 - 1) % len(last_names)]} "
                    f"{index:05d}"
                ),
                email=f"demo.scale.customer.{index:05d}@example.com",
                phone=f"+1-415-555-{1000 + index % 9000:04d}",
                segment=segments[(index - 1) % len(segments)],
                lifetime_value=float(250 + (index * 73) % 19750),
                sentiment=sentiments[(index - 1) % len(sentiments)],
                created_at=now - timedelta(days=(index * 17) % 365),
                owner_id=owner_id,
                dataset_version_id=version.id,
                is_demo=False,
            )
            for index in range(1, missing_customers + 1)
        ]
        db.add_all(generated_customers)
        created += len(generated_customers)
        db.flush()

    customer_ids = [
        row[0]
        for row in db.query(Customer.id)
        .filter(Customer.dataset_version_id == version.id)
        .order_by(Customer.id.asc())
        .all()
    ]
    lead_ids = [
        row[0]
        for row in db.query(Lead.id)
        .filter(Lead.dataset_version_id == version.id)
        .order_by(Lead.id.asc())
        .limit(25)
        .all()
    ]

    transactions = db.query(Transaction).filter(
        Transaction.dataset_version_id == version.id,
    ).all()
    net_revenue = sum(
        (
            Decimal(str(transaction.amount).strip())
            * (
                1
                if transaction.status == "completed"
                else -1
                if transaction.status == "refunded"
                else 0
            )
            for transaction in transactions
        ),
        Decimal("0"),
    )
    missing_revenue = max(Decimal("0"), _DEMO_MIN_REVENUE - net_revenue)
    transaction_count = ceil(missing_revenue / Decimal("1000"))
    if transaction_count:
        db.add_all([
            Transaction(
                reference=f"DEMO-SALE-{index:05d}",
                customer_id=customer_ids[(index - 1) % len(customer_ids)],
                amount=Decimal("1000.00"),
                currency="USD",
                status="completed",
                occurred_at=now - timedelta(days=(index - 1) % 28),
                description="Synthetic demo workspace sale",
                owner_id=owner_id,
                dataset_version_id=version.id,
                is_demo=False,
            )
            for index in range(1, transaction_count + 1)
        ])
        created += transaction_count

    campaign_records = db.query(Campaign).filter(
        Campaign.dataset_version_id == version.id,
    ).order_by(Campaign.id.asc()).all()
    for campaign in campaign_records:
        campaign.status = "active"
        campaign.updated_at = now
    missing_campaigns = max(
        0,
        _DEMO_DASHBOARD_TARGETS["campaigns"] - len(campaign_records),
    )
    sample_customer_ids = customer_ids[:5]
    sample_lead_ids = lead_ids[:5]
    for index in range(1, missing_campaigns + 1):
        name = f"Demo Community Growth {index}"
        campaign_records.append(Campaign(
            name=name,
            objective="Increase awareness",
            platform=("Instagram", "LinkedIn")[index % 2],
            status="active",
            budget=1500.0 + index * 250,
            content="Illustrative demo campaign. Review before use.",
            generation_metadata=json.dumps({
                "campaign_name": name,
                "business_or_product": _DEMO_DATASET_NAME,
                "objective": "Increase awareness",
                "target_audience": "Demo workspace customers and leads",
                "platform": ("Instagram", "LinkedIn")[index % 2],
                "budget": 1500.0 + index * 250,
                "audience_customer_ids": sample_customer_ids,
                "audience_lead_ids": sample_lead_ids,
                "dataset_version_id": version.id,
                "performance_metrics": {
                    "reach": 900 + index * 125,
                    "clicks": 45 + index * 8,
                    "conversions": 8 + index * 2,
                },
            }),
            owner_id=owner_id,
            dataset_version_id=version.id,
            is_demo=False,
            approved=False,
            created_at=now - timedelta(days=index),
        ))
        created += 1
    db.add_all(campaign_records[-missing_campaigns:] if missing_campaigns else [])

    generated_follow_ups = [
        FollowUp(
            lead_id=lead_ids[index % len(lead_ids)] if index % 2 == 0 else None,
            customer_id=customer_ids[index % len(customer_ids)] if index % 2 else None,
            due_at=now + timedelta(days=30 + index % 300),
            status="pending",
            priority=("normal", "high", "urgent", "low")[index % 4],
            channel=("email", "phone", "in_person")[index % 3],
            message="Demo follow-up reminder; no message is sent automatically.",
            owner_id=owner_id,
            dataset_version_id=version.id,
            is_demo=False,
        )
        for index in range(_DEMO_MIN_PENDING_FOLLOW_UPS)
    ]
    db.add_all(generated_follow_ups)
    created += len(generated_follow_ups)

    db.add(DatasetAuditRecord(
        dataset_id=dataset.id,
        dataset_version_id=version.id,
        owner_id=owner_id,
        action=_DEMO_DASHBOARD_ACTION,
        details_json=json.dumps({
            "lead_target": _DEMO_DASHBOARD_TARGETS["leads"],
            "customer_target": _DEMO_DASHBOARD_TARGETS["customers"],
            "campaign_target": _DEMO_DASHBOARD_TARGETS["campaigns"],
            "minimum_net_revenue": str(_DEMO_MIN_REVENUE),
            "generated_pending_follow_ups": len(generated_follow_ups),
            "created": created,
        }),
    ))
    return created


def seed_demo_dataset(
    db: Session,
    owner_id: int,
    *,
    populate_dashboard: bool = True,
) -> dict[str, int]:
    dataset = (
        db.query(BusinessDataset)
        .filter(
            BusinessDataset.owner_id == owner_id,
            BusinessDataset.is_demo.is_(True),
            BusinessDataset.name == _DEMO_DATASET_NAME,
        )
        .first()
    )
    if dataset is not None:
        version = _existing_demo_version(db, dataset)
        created = (
            _populate_demo_dashboard_data(
                db,
                owner_id=owner_id,
                dataset=dataset,
                version=version,
            )
            if populate_dashboard
            else 0
        )
        return {
            "created": created,
            "dataset_id": dataset.id,
            "dataset_version_id": version.id,
        }

    content, rows = _validate_demo_dataset()
    _check_demo_dataset_collisions(db, owner_id=owner_id, rows=rows)
    now = datetime.utcnow()
    activate_demo = (
        db.query(BusinessDataset.id)
        .filter(
            BusinessDataset.owner_id == owner_id,
            BusinessDataset.is_active.is_(True),
        )
        .first()
        is None
    )
    dataset = BusinessDataset(
        name=_DEMO_DATASET_NAME,
        description="Owner-isolated demo records based on the bundled Dataset 1.",
        owner_id=owner_id,
        is_demo=True,
        is_active=activate_demo,
    )
    db.add(dataset)
    db.flush()
    version = DatasetVersion(
        dataset_id=dataset.id,
        owner_id=owner_id,
        version_number=_DEMO_DATASET_VERSION,
        status="ready",
        is_active=activate_demo,
    )
    db.add(version)
    db.flush()

    digest = hashlib.sha256(content).hexdigest()
    batch = ImportBatch(
        dataset_version_id=version.id,
        owner_id=owner_id,
        idempotency_key=f"demo-{owner_id}-{digest}",
        status="completed",
        started_at=now,
        completed_at=now,
        summary_json=json.dumps({
            "total_count": len(rows),
            "valid_count": len(rows),
            "invalid_count": 0,
            "duplicate_count": 0,
            "imported_count": len(rows),
            "categories": _DEMO_RECORD_COUNTS,
        }),
    )
    db.add(batch)
    db.flush()
    uploaded_file = UploadedFile(
        import_batch_id=batch.id,
        owner_id=owner_id,
        original_name=_DEMO_DATASET_PATH.name,
        sha256=digest,
        mime_type="text/csv",
        file_format="csv",
        file_size_bytes=len(content),
        status="imported",
    )
    db.add(uploaded_file)
    db.flush()

    source_rows: dict[int, SourceRow] = {}
    for row_number, result in rows.items():
        source_row = SourceRow(
            dataset_version_id=version.id,
            import_batch_id=batch.id,
            uploaded_file_id=uploaded_file.id,
            owner_id=owner_id,
            source_row_number=row_number,
            raw_json=json.dumps(result.raw, ensure_ascii=False),
            normalized_json=json.dumps(result.normalized, ensure_ascii=False),
            target_table=result.category,
            status="imported",
            error_json=json.dumps({
                "errors": list(result.errors),
                "warnings": list(result.warnings),
                "transformations": list(result.transformations),
            }),
        )
        db.add(source_row)
        source_rows[row_number] = source_row
    db.flush()

    leads_by_email: dict[str, Lead] = {}
    customers_by_email: dict[str, Customer] = {}
    records_by_row: dict[
        int,
        Lead | Customer | Transaction | Campaign | FollowUp,
    ] = {}
    for row_number, result in rows.items():
        values = dict(result.normalized or {})
        values.pop("is_demo", None)
        source_row = source_rows[row_number]
        if result.category == "leads":
            values["created_at"] = datetime.fromisoformat(values["created_at"]) if values.get("created_at") else now
            record = Lead(
                **values,
                owner_id=owner_id,
                dataset_version_id=version.id,
                source_row_id=source_row.id,
                is_demo=False,
                is_training_sample=False,
            )
            leads_by_email[str(record.email).casefold()] = record
        elif result.category == "customers":
            record = Customer(
                **values,
                owner_id=owner_id,
                dataset_version_id=version.id,
                source_row_id=source_row.id,
                is_demo=False,
            )
            customers_by_email[str(record.email).casefold()] = record
        else:
            continue
        db.add(record)
        records_by_row[row_number] = record
    db.flush()

    for row_number, result in rows.items():
        values = dict(result.normalized or {})
        values.pop("is_demo", None)
        source_row = source_rows[row_number]
        if result.category == "transactions":
            customer_email = str(values.pop("customer_email")).casefold()
            values.pop("customer_id", None)
            values["customer_id"] = customers_by_email[customer_email].id
            values["occurred_at"] = datetime.fromisoformat(str(values["occurred_at"]))
            record = Transaction(
                **values,
                owner_id=owner_id,
                dataset_version_id=version.id,
                source_row_id=source_row.id,
                is_demo=False,
            )
        elif result.category == "campaigns":
            customer_emails = values.pop("audience_customer_emails", [])
            lead_audience_emails = values.pop("audience_lead_emails", [])
            performance_metrics = values.pop("performance_metrics", {})
            audience_customer_ids = [
                customers_by_email[email.casefold()].id
                for email in customer_emails
            ]
            audience_lead_ids = [
                leads_by_email[email.casefold()].id
                for email in lead_audience_emails
            ]
            values["generation_metadata"] = json.dumps({
                "campaign_name": values["name"],
                "business_or_product": _DEMO_DATASET_NAME,
                "objective": values["objective"],
                "target_audience": "Customers and leads in this demo dataset",
                "occasion": "Imported demo dataset",
                "platform": values["platform"],
                "budget": values["budget"],
                "tone": "Friendly",
                "audience_customer_ids": audience_customer_ids,
                "audience_lead_ids": audience_lead_ids,
                "dataset_version_id": version.id,
                "performance_metrics": performance_metrics,
            }, ensure_ascii=False)
            values.pop("content", None)
            values.pop("approved", None)
            record = Campaign(
                **values,
                owner_id=owner_id,
                dataset_version_id=version.id,
                is_demo=False,
                approved=False,
            )
        elif result.category == "follow_ups":
            lead_email = values.pop("lead_email", None)
            customer_email = values.pop("customer_email", None)
            values["due_at"] = datetime.fromisoformat(str(values["due_at"]))
            values["lead_id"] = (
                leads_by_email[lead_email.casefold()].id if lead_email else None
            )
            values["customer_id"] = (
                customers_by_email[customer_email.casefold()].id
                if customer_email
                else None
            )
            record = FollowUp(
                **values,
                owner_id=owner_id,
                dataset_version_id=version.id,
                is_demo=False,
            )
        else:
            continue
        db.add(record)
        records_by_row[row_number] = record
    db.flush()

    for row_number, record in records_by_row.items():
        source_rows[row_number].target_record_id = record.id
    db.add(DatasetAuditRecord(
        dataset_id=dataset.id,
        dataset_version_id=version.id,
        owner_id=owner_id,
        action="demo_dataset_seeded",
        details_json=json.dumps({
            "source": _DEMO_DATASET_PATH.name,
            "record_counts": _DEMO_RECORD_COUNTS,
        }),
    ))
    dashboard_created = (
        _populate_demo_dashboard_data(
            db,
            owner_id=owner_id,
            dataset=dataset,
            version=version,
        )
        if populate_dashboard
        else 0
    )
    return {
        "created": len(records_by_row) + dashboard_created,
        "dataset_id": dataset.id,
        "dataset_version_id": version.id,
    }
