"""Pydantic Schemas for Step 19 AI Receptionist, Tool Logs & Knowledge Base."""

from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AIReceptionistTurnRequest(BaseModel):
    branch_id: uuid.UUID
    conversation_id: Optional[uuid.UUID] = None
    from_phone: str = Field(..., min_length=7, max_length=30)
    message_text: str = Field(..., min_length=1, max_length=2000)
    msg_type: str = Field(default="text")
    idempotency_key: Optional[str] = Field(None, max_length=150)
    send_whatsapp_reply: bool = Field(
        default=False,
        description="Whether to dispatch generated reply via WhatsAppService (sandbox/live)",
    )


class AIReceptionistTurnResponse(BaseModel):
    conversation_id: uuid.UUID
    status: str  # ok | escalated | paused_human | rate_limited | media_unsupported | fallback
    reply_text: str
    escalated: bool = False
    escalation_reason: Optional[str] = None
    tools_used: List[str] = Field(default_factory=list)
    guardrail_passed: bool = True
    guardrail_notes: List[str] = Field(default_factory=list)
    prompt_version: str
    llm_model: str
    conversation_state: Dict[str, Any] = Field(default_factory=dict)
    outbound_wa_message_id: Optional[str] = None


class AIActionLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    conversation_id: Optional[uuid.UUID] = None
    actor_kind: str
    tool_name: str
    arguments: Dict[str, Any]
    result_summary: Optional[Dict[str, Any]] = None
    status: str
    latency_ms: int
    llm_model: Optional[str] = None
    prompt_version: Optional[str] = None
    tokens_in: int
    tokens_out: int
    created_at: datetime


class KnowledgeArticleCreate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    title: str = Field(..., min_length=2, max_length=200)
    category: Literal["faq", "aftercare", "product", "policy"] = "faq"
    content: str = Field(..., min_length=5, max_length=4000)
    keywords: List[str] = Field(default_factory=list, max_length=20)
    is_active: bool = True


class KnowledgeArticleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    title: str
    category: str
    content: str
    keywords: List[str] = Field(default_factory=list)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AIPendingActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    conversation_id: uuid.UUID
    customer_id: Optional[uuid.UUID] = None
    action_type: str
    status: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    result_snapshot: Optional[Dict[str, Any]] = None
    created_at_turn: int
    expires_at: datetime
    consumed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


# ============================================================================
# STEP 28: OWNER / MANAGER AI BUSINESS ASSISTANT & BRIEFINGS SCHEMAS
# ============================================================================


class OwnerAssistantChatRequest(BaseModel):
    session_id: Optional[uuid.UUID] = None
    branch_id: Optional[uuid.UUID] = None
    message: str = Field(..., min_length=1, max_length=2500)
    idempotency_key: Optional[str] = Field(None, max_length=150)


class OwnerAssistantPendingSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action_type: str
    status: str
    branch_id: Optional[uuid.UUID] = None
    preview_summary: Dict[str, Any] = Field(default_factory=dict)
    result_snapshot: Optional[Dict[str, Any]] = None
    expires_at: datetime
    confirmed_at: Optional[datetime] = None


class OwnerAssistantChatResponse(BaseModel):
    session_id: uuid.UUID
    status: str  # ok | fallback | rate_limited | error
    reply_text: str
    actual_data_points: List[str] = Field(default_factory=list)
    suggestions: List[str] = Field(default_factory=list)
    data_limitations: List[str] = Field(default_factory=list)
    tools_used: List[str] = Field(default_factory=list)
    pending_action: Optional[OwnerAssistantPendingSummary] = None
    guardrail_passed: bool = True
    guardrail_notes: List[str] = Field(default_factory=list)
    prompt_version: str
    llm_model: str
    turn_count: int = 0


class OwnerAssistantSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    title: str
    messages: List[Dict[str, Any]] = Field(default_factory=list)
    turn_count: int
    last_active_at: datetime
    created_at: datetime


class OwnerActionConfirmRequest(BaseModel):
    submit_for_approval: bool = True


class BriefingScheduleUpsertRequest(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    morning_enabled: bool = True
    morning_time: str = Field(default="08:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    evening_enabled: bool = True
    evening_time: str = Field(default="20:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    delivery_channel: Literal["dashboard", "whatsapp", "both"] = "dashboard"
    recipient_phone: Optional[str] = Field(None, max_length=30)
    is_active: bool = True

    @field_validator("recipient_phone")
    @classmethod
    def check_phone_if_set(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        return v.strip()


class BriefingScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    morning_enabled: bool
    morning_time: str
    evening_enabled: bool
    evening_time: str
    timezone: str
    delivery_channel: str
    recipient_phone: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BriefingGenerateRequest(BaseModel):
    briefing_type: Literal["morning", "evening"] = "morning"
    branch_id: Optional[uuid.UUID] = None
    brief_date: Optional[date] = None


class BriefingRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    schedule_id: Optional[uuid.UUID] = None
    user_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    briefing_type: str
    brief_date: str
    summary_text: str
    grounded_metrics: Dict[str, Any] = Field(default_factory=dict)
    suggestions: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    delivery_channel: str
    notification_id: Optional[uuid.UUID] = None
    created_at: datetime


class ProcessBriefingsResponse(BaseModel):
    evaluated_schedules: int = 0
    briefings_generated: int = 0
    whatsapp_dispatched: int = 0
    skipped_not_due: int = 0
    skipped_already_sent: int = 0
    details: List[Dict[str, Any]] = Field(default_factory=list)
