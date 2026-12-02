"""Pydantic Schemas for Step 18 WhatsApp Integration Boundary, Webhooks, & Diagnostics."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.customer import normalize_phone_e164


class InteractiveButtonInput(BaseModel):
    id: str = Field(..., min_length=1, max_length=256)
    title: str = Field(..., min_length=1, max_length=20)


class WhatsAppSendRequest(BaseModel):
    branch_id: uuid.UUID
    to_phone: str = Field(..., description="Recipient WhatsApp number (normalized to E.164)")
    msg_type: Literal["text", "template", "interactive"] = "text"
    body: Optional[str] = Field(None, max_length=4096)
    template_key: Optional[str] = Field(None, max_length=120)
    template_vars: Dict[str, Any] = Field(default_factory=dict)
    language_code: str = Field(default="en", max_length=15)
    buttons: List[InteractiveButtonInput] = Field(default_factory=list, max_length=3)
    header_text: Optional[str] = Field(None, max_length=60)
    footer_text: Optional[str] = Field(None, max_length=60)
    idempotency_key: Optional[str] = Field(None, max_length=150)

    @field_validator("to_phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_phone_e164(v)


class WhatsAppSimulateInboundRequest(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    phone_number_id: Optional[str] = Field(None, max_length=100)
    from_phone: str = Field(..., description="Simulated sender phone")
    contact_name: Optional[str] = Field(None, max_length=150)
    msg_type: Literal["text", "interactive", "image", "audio", "document"] = "text"
    body: Optional[str] = Field(None, max_length=2000)
    interactive_reply_id: Optional[str] = Field(None, max_length=256)
    wa_message_id: Optional[str] = Field(None, max_length=150)
    simulate_status_only: Optional[Literal["sent", "delivered", "read", "failed"]] = None
    target_wa_message_id: Optional[str] = Field(None, max_length=150)
    error_code: Optional[str] = Field(None, max_length=80)
    error_message: Optional[str] = Field(None, max_length=500)


class WhatsAppMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    direction: str
    wa_message_id: Optional[str] = None
    msg_type: str
    body: Optional[str] = None
    template_name: Optional[str] = None
    media: Optional[Dict[str, Any]] = None
    interactive_payload: Optional[Dict[str, Any]] = None
    status: str
    retry_count: int = 0
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    sent_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    created_at: datetime


class WhatsAppConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    customer_id: Optional[uuid.UUID] = None
    customer_name: Optional[str] = None
    wa_phone: str
    phone_number_id: Optional[str] = None
    kind: str
    status: str
    last_inbound_at: Optional[datetime] = None
    window_open_until: Optional[datetime] = None
    is_within_24h_window: bool = False
    last_message_preview: Optional[str] = None
    unread_count: int = 0
    created_at: datetime
    updated_at: datetime


class WhatsAppTemplateInfo(BaseModel):
    key: str
    provider_name: str
    category: str
    language_code: str
    required_params: List[str]
    description: str


class WhatsAppIntegrationStatusResponse(BaseModel):
    provider: str
    sandbox_mode: bool
    api_version: str
    credentials_configured: bool
    app_secret_configured: bool
    verify_token_configured: bool
    phone_number_id_configured: bool
    webhook_url_path: str
    webhook_verify_url_path: str
    branches_configured_count: int
    total_conversations: int
    total_messages: int
    recent_webhook_events_count: int
    templates_registered_count: int
    setup_notes: List[str]
