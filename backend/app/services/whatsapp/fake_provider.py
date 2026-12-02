"""Safe Sandbox / Fake WhatsApp Provider for Development & Automated Tests."""

import hashlib
import hmac
from typing import Any, Dict, List, Optional
import uuid

from app.services.whatsapp.meta_cloud_provider import MetaCloudWhatsAppProvider
from app.services.whatsapp.provider import (
    InteractiveButton,
    NormalizedWebhookEvent,
    OutboundSendResult,
    WhatsAppProvider,
)


class FakeWhatsAppProvider(WhatsAppProvider):
    """
    Deterministic sandbox adapter using Meta Cloud API webhook formats
    without requiring live Meta approval or external API calls.
    """

    provider_name = "fake"

    def __init__(
        self,
        app_secret: str = "dev-wa-app-secret-123",
        verify_token: str = "dev-wa-webhook-verify-token",
    ):
        self.app_secret = app_secret or "dev-wa-app-secret-123"
        self.verify_token = verify_token or "dev-wa-webhook-verify-token"
        self._meta_parser = MetaCloudWhatsAppProvider(
            app_secret=self.app_secret,
            verify_token=self.verify_token,
        )
        self.outbox: List[Dict[str, Any]] = []
        self.marked_read_ids: List[str] = []
        # Test controls: number of simulated transient failures before next send succeeds
        self._transient_failures_remaining: int = 0
        self._forced_permanent_error: Optional[tuple[str, str]] = None

    def seed_transient_failures(self, count: int) -> None:
        self._transient_failures_remaining = max(0, count)

    def seed_permanent_failure(self, error_code: str, error_message: str) -> None:
        self._forced_permanent_error = (error_code, error_message)

    def clear_seeded_errors(self) -> None:
        self._transient_failures_remaining = 0
        self._forced_permanent_error = None

    def sign_payload(self, raw_body: bytes) -> str:
        digest = hmac.new(
            self.app_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return f"sha256={digest}"

    def verify_webhook_handshake(
        self,
        mode: Optional[str],
        verify_token: Optional[str],
        challenge: Optional[str],
    ) -> Optional[str]:
        return self._meta_parser.verify_webhook_handshake(mode, verify_token, challenge)

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature_header: Optional[str],
    ) -> bool:
        return self._meta_parser.verify_webhook_signature(raw_body, signature_header)

    def parse_webhook_payload(self, payload: Dict[str, Any]) -> NormalizedWebhookEvent:
        event = self._meta_parser.parse_webhook_payload(payload)
        event.provider = self.provider_name
        return event

    def _simulate_send(self, record: Dict[str, Any]) -> OutboundSendResult:
        if self._forced_permanent_error:
            code, msg = self._forced_permanent_error
            return OutboundSendResult(
                success=False,
                provider=self.provider_name,
                status="failed",
                is_retryable=False,
                error_code=code,
                error_message=msg,
                raw_response={"simulated": True, "permanent_error": code},
            )

        if self._transient_failures_remaining > 0:
            self._transient_failures_remaining -= 1
            return OutboundSendResult(
                success=False,
                provider=self.provider_name,
                status="failed",
                is_retryable=True,
                error_code="RATE_LIMIT_429",
                error_message="Simulated transient provider rate limit.",
                raw_response={"simulated": True, "retryable": True},
            )

        wa_msg_id = f"wamid.fake.{uuid.uuid4().hex[:16]}"
        self.outbox.append({**record, "wa_message_id": wa_msg_id})
        return OutboundSendResult(
            success=True,
            provider=self.provider_name,
            wa_message_id=wa_msg_id,
            status="sent",
            raw_response={"simulated": True, "wa_message_id": wa_msg_id},
        )

    async def send_text(
        self,
        to_phone_e164: str,
        body: str,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        return self._simulate_send(
            {
                "type": "text",
                "to_phone_e164": to_phone_e164,
                "body": body,
                "phone_number_id": phone_number_id,
            }
        )

    async def send_template(
        self,
        to_phone_e164: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[List[Dict[str, Any]]] = None,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        return self._simulate_send(
            {
                "type": "template",
                "to_phone_e164": to_phone_e164,
                "template_name": template_name,
                "language_code": language_code,
                "components": components or [],
                "phone_number_id": phone_number_id,
            }
        )

    async def send_interactive(
        self,
        to_phone_e164: str,
        body_text: str,
        buttons: List[InteractiveButton],
        header_text: Optional[str] = None,
        footer_text: Optional[str] = None,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        return self._simulate_send(
            {
                "type": "interactive",
                "to_phone_e164": to_phone_e164,
                "body": body_text,
                "buttons": [b.model_dump() for b in buttons],
                "header_text": header_text,
                "footer_text": footer_text,
                "phone_number_id": phone_number_id,
            }
        )

    async def mark_as_read(
        self,
        wa_message_id: str,
        phone_number_id: Optional[str] = None,
    ) -> bool:
        self.marked_read_ids.append(wa_message_id)
        return True
