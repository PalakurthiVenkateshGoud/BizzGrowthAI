from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.models import (
    BusinessSetting,
    Campaign,
    Conversation,
    Customer,
    FollowUp,
    Lead,
    Product,
)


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
