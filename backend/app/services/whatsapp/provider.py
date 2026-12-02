"""Provider-Neutral WhatsApp Integration Contract & PII-Safe Logging Helpers."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.core.logging import mask_pii


def mask_phone_for_log(phone: Optional[str]) -> str:
    """Returns a PII-safe masked representation keeping at most the last 4 digits."""
    if not phone:
        return "[NONE]"
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) <= 4:
        return "****"
    return f"***{digits[-4:]}"


def redact_webhook_payload_for_storage(data: Any) -> Any:
    """
    Scrubs unnecessary raw customer PII (message text bodies, profile display names,
    full phone numbers) before persisting webhook_events audit records in DB.
    Preserves message IDs, event types, statuses, error codes, and phone_number_id.
    """
    if isinstance(data, dict):
        redacted: Dict[str, Any] = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl == "body" and isinstance(v, str):
                redacted[k] = f"[REDACTED_TEXT len={len(v)}]"
            elif kl in ("name", "profile_name") and isinstance(v, str):
                redacted[k] = "[REDACTED_NAME]"
            elif kl in ("from", "recipient_id", "wa_id") and isinstance(v, str):
                redacted[k] = mask_phone_for_log(v)
            elif kl in ("access_token", "app_secret", "verify_token", "authorization"):
                redacted[k] = "[REDACTED_SECRET]"
            else:
                redacted[k] = redact_webhook_payload_for_storage(v)
        return redacted
    if isinstance(data, list):
        return [redact_webhook_payload_for_storage(item) for item in data]
    if isinstance(data, str):
        return mask_pii(data)
    return data


class InteractiveButton(BaseModel):
    id: str
    title: str


class NormalizedInboundMessage(BaseModel):
    """Provider-neutral representation of a parsed inbound WhatsApp message."""

    wa_message_id: str
    from_phone_e164: str
    contact_name: Optional[str] = None
    phone_number_id: Optional[str] = None
    timestamp: datetime
    msg_type: str  # text | interactive | image | audio | video | document | location | unknown
    body: Optional[str] = None
    interactive_reply_id: Optional[str] = None
    interactive_reply_title: Optional[str] = None
    media: Optional[Dict[str, Any]] = None


class NormalizedStatusUpdate(BaseModel):
    """Provider-neutral delivery receipt callback (sent/delivered/read/failed)."""

    wa_message_id: str
    recipient_phone_e164: Optional[str] = None
    phone_number_id: Optional[str] = None
    status: str  # sent | delivered | read | failed
    timestamp: datetime
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class NormalizedWebhookEvent(BaseModel):
    """Aggregated parsed webhook batch from any WhatsApp provider."""

    provider: str
    messages: List[NormalizedInboundMessage] = Field(default_factory=list)
    statuses: List[NormalizedStatusUpdate] = Field(default_factory=list)


class OutboundSendResult(BaseModel):
    """Normalized result returned by provider adapters after attempting message delivery."""

    success: bool
    provider: str
    wa_message_id: Optional[str] = None
    status: str = "sent"  # sent | failed
    is_retryable: bool = False
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    raw_response: Dict[str, Any] = Field(default_factory=dict)


class WhatsAppProvider(ABC):
    """Abstract integration boundary so switching BSP / Cloud API changes one adapter."""

    provider_name: str = "base"

    @abstractmethod
    def verify_webhook_handshake(self, mode: Optional[str], verify_token: Optional[str], challenge: Optional[str]) -> Optional[str]:
        """Validates provider GET verification handshake and returns challenge string if valid."""
        pass

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, signature_header: Optional[str]) -> bool:
        """Validates cryptographic webhook signature over raw request bytes."""
        pass

    @abstractmethod
    def parse_webhook_payload(self, payload: Dict[str, Any]) -> NormalizedWebhookEvent:
        """Parses provider-specific webhook JSON into normalized messages and status updates."""
        pass

    @abstractmethod
    async def send_text(
        self,
        to_phone_e164: str,
        body: str,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        """Sends a free-form session text message (subject to 24h customer-service window)."""
        pass

    @abstractmethod
    async def send_template(
        self,
        to_phone_e164: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[List[Dict[str, Any]]] = None,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        """Sends a pre-approved template message (allowed inside or outside 24h window)."""
        pass

    @abstractmethod
    async def send_interactive(
        self,
        to_phone_e164: str,
        body_text: str,
        buttons: List[InteractiveButton],
        header_text: Optional[str] = None,
        footer_text: Optional[str] = None,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        """Sends interactive reply buttons within the active 24h session window."""
        pass

    @abstractmethod
    async def mark_as_read(
        self,
        wa_message_id: str,
        phone_number_id: Optional[str] = None,
    ) -> bool:
        """Marks an inbound message as read at the provider if supported."""
        pass
