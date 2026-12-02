"""Pydantic Schemas for Step 22 Customer Segments, Retention Rules & Campaigns."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional, Union
import uuid

from pydantic import BaseModel, ConfigDict, Field


ALLOWED_SEGMENT_FIELDS = Literal[
    "last_visit_days_ago",
    "new_customer_days",
    "visits_count_90d",
    "total_spend",
    "has_wallet_balance",
    "birthday_month",
    "preferred_branch_id",
    "visited_service_category",
    "visited_service_id",
    "marketing_opt_in",
    "whatsapp_opt_in",
]

ALLOWED_SEGMENT_OPS = Literal["=", "!=", ">=", "<=", ">", "<", "in"]


class SegmentRuleCondition(BaseModel):
    field: ALLOWED_SEGMENT_FIELDS
    op: ALLOWED_SEGMENT_OPS
    value: Union[str, int, float, bool, List[str]]


class SegmentCriteria(BaseModel):
    match_mode: Literal["all", "any"] = "all"
    rules: List[SegmentRuleCondition] = Field(default_factory=list, max_length=15)


class CustomerSegmentCreate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=500)
    criteria: SegmentCriteria


class CustomerSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    name: str
    description: Optional[str] = None
    segment_key: Optional[str] = None
    criteria: Dict[str, Any] = Field(default_factory=dict)
    is_system: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class SegmentPreviewRequest(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    criteria: SegmentCriteria
    include_opted_out_in_sample: bool = False
    limit: int = Field(default=10, ge=1, le=50)


class SegmentCustomerSample(BaseModel):
    """Privacy-safe preview row (phone masked, no private notes/emails)."""

    customer_id: uuid.UUID
    full_name: str
    masked_phone: str
    marketing_opt_in: bool
    whatsapp_opt_in: bool
    last_visit_at: Optional[datetime] = None
    total_spend: Decimal = Decimal("0.00")


class SegmentPreviewResponse(BaseModel):
    total_matched: int
    eligible_opted_in_count: int
    excluded_opt_out_count: int
    sample: List[SegmentCustomerSample] = Field(default_factory=list)


class RetentionRuleUpdate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    is_enabled: Optional[bool] = None
    segment_id: Optional[uuid.UUID] = None
    cooldown_days: Optional[int] = Field(None, ge=0, le=365)
    config: Optional[Dict[str, Any]] = None


class RetentionRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    segment_id: Optional[uuid.UUID] = None
    rule_type: str
    name: str
    is_enabled: bool
    template_key: str
    config: Dict[str, Any] = Field(default_factory=dict)
    cooldown_days: int
    last_run_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class RetentionRunSummaryResponse(BaseModel):
    evaluated_rules: int = 0
    notifications_sent: int = 0
    skipped_opt_out: int = 0
    skipped_freq_cap: int = 0
    skipped_cooldown_or_existing: int = 0
    skipped_quiet_hours: int = 0
    details: List[Dict[str, Any]] = Field(default_factory=list)


class CampaignOfferSpec(BaseModel):
    """Validated promotional offer tied to approved pricing rules."""

    promo_code: Optional[str] = Field(None, min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    discount_type: Literal["percent", "fixed"] = "percent"
    discount_value: Decimal = Field(..., gt=0)
    max_discount: Optional[Decimal] = Field(None, gt=0)
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    min_subtotal: Optional[Decimal] = Field(None, ge=0)
    service_ids: List[uuid.UUID] = Field(default_factory=list)


class CampaignCreate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    segment_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=500)
    campaign_type: Literal["festive_offer", "birthday_offer", "inactive_winback", "repeat_service_reminder"] = "festive_offer"
    template_key: Literal["festive_offer", "birthday_offer", "inactive_winback", "repeat_service_reminder"] = "festive_offer"
    offer_text: str = Field(..., min_length=3, max_length=250)
    pricing_rule_id: Optional[uuid.UUID] = None
    offer: Optional[CampaignOfferSpec] = None
    schedule_at: Optional[datetime] = None
    submit_for_approval: bool = False


class CampaignUpdate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    segment_id: Optional[uuid.UUID] = None
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=500)
    campaign_type: Optional[Literal["festive_offer", "birthday_offer", "inactive_winback", "repeat_service_reminder"]] = None
    template_key: Optional[Literal["festive_offer", "birthday_offer", "inactive_winback", "repeat_service_reminder"]] = None
    offer_text: Optional[str] = Field(None, min_length=3, max_length=250)
    pricing_rule_id: Optional[uuid.UUID] = None
    offer: Optional[CampaignOfferSpec] = None
    schedule_at: Optional[datetime] = None


class CampaignApprovalDecision(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class CampaignStatusUpdate(BaseModel):
    status: Literal["scheduled", "paused", "cancelled"]


class CampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    segment_id: Optional[uuid.UUID] = None
    name: str
    description: Optional[str] = None
    campaign_type: str
    template_key: str
    template_vars: Dict[str, Any] = Field(default_factory=dict)
    pricing_rule_id: Optional[uuid.UUID] = None
    offer_details: Dict[str, Any] = Field(default_factory=dict)
    schedule_at: datetime
    status: str
    approval_status: str = "pending_approval"
    created_by: Optional[uuid.UUID] = None
    approved_by: Optional[uuid.UUID] = None
    approved_at: Optional[datetime] = None
    approval_note: Optional[str] = None
    stats: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class CampaignPreviewResponse(BaseModel):
    campaign_id: uuid.UUID
    template_key: str
    rendered_message_preview: str
    audience_matched: int
    eligible_opted_in: int
    excluded_opt_out: int
    sample_recipients: List[SegmentCustomerSample] = Field(default_factory=list)
    validated_offer: Dict[str, Any] = Field(default_factory=dict)


class CampaignAnalyticsResponse(BaseModel):
    campaign_id: uuid.UUID
    status: str
    approval_status: str
    total_recipients: int = 0
    sent: int = 0
    delivered: int = 0
    read: int = 0
    failed: int = 0
    skipped_opt_out: int = 0
    skipped_freq_cap: int = 0
    booked_after_count: int = 0
    delivery_rate_pct: float = 0.0
    read_rate_pct: float = 0.0


class CampaignRunSummaryResponse(BaseModel):
    campaigns_processed: int = 0
    sent: int = 0
    skipped_opt_out: int = 0
    skipped_freq_cap: int = 0
    skipped_quiet_hours: int = 0
    skipped_unapproved: int = 0
    failed: int = 0
