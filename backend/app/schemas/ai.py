"""Pydantic Schemas for Step 19 AI Receptionist, Tool Logs & Knowledge Base."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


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
