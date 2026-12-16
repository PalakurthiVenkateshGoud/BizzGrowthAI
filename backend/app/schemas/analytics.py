from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator


ScopeStatus = Literal["ready", "empty", "insufficient_data"]
ValueStatus = Literal["ready", "empty", "stored_value", "catalog_value", "planned_value", "insufficient_data"]


class AnalyticsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date | None = None
    end_date: date | None = None
    dataset_version_id: int | None = Field(default=None, ge=1)
    timezone: str = Field(default="UTC", min_length=1, max_length=80)
    include_demo: bool = False
    status: str | None = Field(default=None, min_length=1, max_length=80)
    source: str | None = Field(default=None, min_length=1, max_length=80)
    segment: str | None = Field(default=None, min_length=1, max_length=80)
    platform: str | None = Field(default=None, min_length=1, max_length=80)
    limit: int = Field(default=100, ge=1, le=500)

    @model_validator(mode="after")
    def validate_range_and_timezone(self) -> "AnalyticsQuery":
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        if self.timezone not in {"UTC", "Asia/Kolkata"}:
            try:
                ZoneInfo(self.timezone)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError("timezone must be a valid IANA timezone") from exc
        return self


class AnalyticsScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ScopeStatus
    total: int


class DistributionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str
    count: int


class LeadConversionOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    converted: int
    lost: int
    denominator: int
    conversion_rate_percent: float | None
    status: Literal["ready", "insufficient_data"]


class PredictedConversion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["insufficient_data"]
    message: str


class LeadAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: AnalyticsScope
    status_distribution: list[DistributionItem]
    source_distribution: list[DistributionItem]
    conversion_outcome: LeadConversionOutcome
    predicted_conversion: PredictedConversion


class StoredValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ValueStatus
    value: float | None
    currency: Literal["unavailable"]
    caveat: str


class CustomerAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: AnalyticsScope
    segment_distribution: list[DistributionItem]
    stored_sentiment_distribution: list[DistributionItem]
    stored_lifetime_value: StoredValue


class CustomerMetricAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["available", "insufficient_data", "unavailable"]
    caveat: str | None = None
    reason: str | None = None
    source: list[str] | None = None
    value: float | None = None
    currency: Literal["unavailable"] | None = None


class CustomerIntelligenceAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_count: AnalyticsScope
    stored_segment_distribution: CustomerMetricAvailability
    stored_lifetime_value: StoredValue
    stored_sentiment_distribution: CustomerMetricAvailability
    repeat_purchase: CustomerMetricAvailability
    customer_activity: CustomerMetricAvailability
    retention: CustomerMetricAvailability
    churn: CustomerMetricAvailability
    verified_lifetime_value: CustomerMetricAvailability
    customer_engagement: CustomerMetricAvailability
    measured_sentiment: CustomerMetricAvailability


class CustomerIntelligenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str
    date_inclusivity: Literal["[start_date, end_date)"]
    customer: CustomerAnalyticsResponse
    availability: CustomerIntelligenceAvailability


class CustomerRecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        default="Suggest cautious, source-backed customer engagement actions.",
        min_length=1,
        max_length=500,
    )


class CustomerRecommendationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["insufficient_data", "generated"]
    recommendation: str | None = None
    model: str | None = None
    limitations: list[str]


class ProductCatalogValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["catalog_value", "insufficient_data"]
    value: float | None
    currency: Literal["unavailable"]
    caveat: str


class ProductAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: AnalyticsScope
    in_stock_count: int
    catalog_price_sum: ProductCatalogValue


class PlannedBudgetValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["planned_value", "insufficient_data"]
    value: float | None
    currency: Literal["unavailable"]
    caveat: str


class CampaignAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: AnalyticsScope
    status_distribution: list[DistributionItem]
    planned_budget: PlannedBudgetValue


class FollowUpPriorityItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    lead_id: int | None
    customer_id: int | None
    due_at: datetime
    status: Literal["pending", "overdue"]
    priority: Literal["low", "medium", "normal", "high", "urgent"]
    channel: str
    contact_name: str
    contact_email: str | None


class FollowUpAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: AnalyticsScope
    status_distribution: list[DistributionItem]
    priority_items: list[FollowUpPriorityItem] = Field(default_factory=list)


class RevenueBreakdownItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str
    gross_sales: float
    refunds: float
    net_sales: float
    transaction_count: int


class RevenueAnalyticsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: AnalyticsScope
    currency: str | None
    gross_sales: float | None
    refunds: float | None
    net_sales: float | None
    currency_breakdown: list[RevenueBreakdownItem]


class AnalyticsUnavailable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["unavailable"]
    reason: str
    metrics: list[str]


class AnalyticsFilterResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_demo: bool
    dataset_version_id: int | None = None
    status: str | None
    source: str | None
    segment: str | None
    platform: str | None
    limit: int


class AnalyticsSnapshotResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str
    date_inclusivity: Literal["[start_date, end_date)"]
    filters: AnalyticsFilterResponse
    leads: LeadAnalyticsResponse
    customers: CustomerAnalyticsResponse
    all_time_customers: AnalyticsScope
    products: ProductAnalyticsResponse
    revenue: RevenueAnalyticsResponse
    campaigns: CampaignAnalyticsResponse
    follow_ups: FollowUpAnalyticsResponse
    unavailable: AnalyticsUnavailable
