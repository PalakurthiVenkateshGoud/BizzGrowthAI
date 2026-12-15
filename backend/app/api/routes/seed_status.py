from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.seed import seed_database
from app.models import (
    BusinessSetting,
    Campaign,
    Conversation,
    Customer,
    FollowUp,
    Lead,
    Product,
)

router = APIRouter()


@router.post("/seed")
def seed(db: Session = Depends(get_db)):
    return {"seeded": True, "data_type": "demo", **seed_database(db)}


@router.get("/seed/status")
def seed_status(db: Session = Depends(get_db)):
    return {
        "demo": True,
        "counts": {
            "leads": db.query(Lead).filter(Lead.is_demo == True).count(),
            "customers": db.query(Customer).filter(Customer.is_demo == True).count(),
            "products": db.query(Product).filter(Product.is_demo == True).count(),
            "campaigns": db.query(Campaign).filter(Campaign.is_demo == True).count(),
            "follow_ups": db.query(FollowUp).filter(FollowUp.is_demo == True).count(),
            "conversations": db.query(Conversation).filter(Conversation.is_demo == True).count(),
            "business_settings": db.query(BusinessSetting).filter(BusinessSetting.is_demo == True).count(),
        },
    }
