from datetime import date
from dataclasses import replace
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi import status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.analytics import (
    AnalyticsQuery,
    AnalyticsSnapshotResponse,
    AnalyticsUnavailable,
    CampaignAnalyticsResponse,
    CustomerAnalyticsResponse,
    CustomerIntelligenceResponse,
    CustomerRecommendationRequest,
    CustomerRecommendationResponse,
    FollowUpAnalyticsResponse,
    LeadAnalyticsResponse,
    ProductAnalyticsResponse,
    RevenueAnalyticsResponse,
)
from app.services.analytics import (
    AnalyticsDateRange,
    AnalyticsFilters,
    AnalyticsValidationError,
    analytics_snapshot,
    campaign_analytics,
    customer_analytics,
    customer_intelligence_analytics,
    followup_analytics,
    lead_analytics,
    product_analytics,
    revenue_analytics,
    unavailable_analytics,
)
from app.services.groq import (
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
    generate_customer_recommendations,
)
from app.services.dataset_context import resolve_dataset_context

router = APIRouter()


def parse_analytics_query(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    dataset_version_id: int | None = Query(default=None, ge=1),
    timezone: str = Query(default="UTC", min_length=1, max_length=80),
    include_demo: bool = Query(default=False),
    status: str | None = Query(default=None, min_length=1, max_length=80),
    source: str | None = Query(default=None, min_length=1, max_length=80),
    segment: str | None = Query(default=None, min_length=1, max_length=80),
    platform: str | None = Query(default=None, min_length=1, max_length=80),
    limit: int = Query(default=100, ge=1, le=500),
) -> AnalyticsQuery:
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date must be on or before end_date",
        )
    if timezone not in {"UTC", "Asia/Kolkata"}:
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(
                status_code=422,
                detail="timezone must be a valid IANA timezone",
            ) from None
    try:
        return AnalyticsQuery(
            start_date=start_date,
            end_date=end_date,
            dataset_version_id=dataset_version_id,
            timezone=timezone,
            include_demo=include_demo,
            status=status,
            source=source,
            segment=segment,
            platform=platform,
            limit=limit,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _filters(query: AnalyticsQuery) -> AnalyticsFilters:
    return AnalyticsFilters(
        include_demo=query.include_demo,
        dataset_version_id=query.dataset_version_id,
        status=query.status,
        source=query.source,
        segment=query.segment,
        platform=query.platform,
        limit=query.limit,
        date_range=AnalyticsDateRange(
            start_date=query.start_date,
            end_date=query.end_date,
            timezone_name=query.timezone,
        ),
    )


def _invalid_parameters(exc: AnalyticsValidationError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _validate_dataset_version(db: Session, dataset_version_id: int | None) -> None:
    if dataset_version_id is not None:
        context = resolve_dataset_context(db, dataset_version_id=dataset_version_id)
        if context is None:
            raise HTTPException(status_code=404, detail="Dataset version not found.")


@router.get("/analytics", response_model=AnalyticsSnapshotResponse)
def get_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return analytics_snapshot(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/leads", response_model=LeadAnalyticsResponse)
def get_lead_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return lead_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/customers", response_model=CustomerAnalyticsResponse)
def get_customer_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return customer_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/revenue", response_model=RevenueAnalyticsResponse)
def get_revenue_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return revenue_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/customers/intelligence", response_model=CustomerIntelligenceResponse)
def get_customer_intelligence(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return customer_intelligence_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.post(
    "/analytics/customers/recommendations",
    response_model=CustomerRecommendationResponse,
)
async def get_customer_recommendations(
    payload: CustomerRecommendationRequest,
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        filters = replace(_filters(query), include_demo=False)
        context = customer_intelligence_analytics(db, filters)
        customer_scope = context["customer"]["scope"]
        if (
            customer_scope["status"] != "ready"
            or int(customer_scope["total"]) < 1
        ):
            return {
                "status": "insufficient_data",
                "recommendation": None,
                "model": None,
                "limitations": [
                    "No eligible customers in the active dataset are available.",
                    "Repeat purchase, activity, retention, churn, engagement, "
                    "measured sentiment, and verified lifetime value remain unavailable.",
                ],
            }

        try:
            recommendation = await generate_customer_recommendations(
                prompt=payload.prompt,
                context=context,
            )
        except GroqUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except GroqTimeoutError as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=str(exc),
            ) from exc
        except GroqResponseError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

        return {
            "status": "generated",
            "recommendation": str(recommendation),
            "model": getattr(recommendation, "model", None),
            "limitations": [
                "Stored segment and sentiment values are labels, not measured behavior.",
                "Stored lifetime_value is not verified revenue or CLV.",
                "Purchase, activity, retention, churn, engagement, and measured "
                "sentiment evidence remains unavailable.",
            ],
        }
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/products", response_model=ProductAnalyticsResponse)
def get_product_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return product_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/campaigns", response_model=CampaignAnalyticsResponse)
def get_campaign_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return campaign_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/follow-ups", response_model=FollowUpAnalyticsResponse)
def get_followup_analytics(
    query: AnalyticsQuery = Depends(parse_analytics_query),
    db: Session = Depends(get_db),
) -> dict:
    _validate_dataset_version(db, query.dataset_version_id)
    try:
        return followup_analytics(db, _filters(query))
    except AnalyticsValidationError as exc:
        raise _invalid_parameters(exc) from exc


@router.get("/analytics/unavailable", response_model=AnalyticsUnavailable)
def get_unavailable_analytics() -> dict:
    return unavailable_analytics()
