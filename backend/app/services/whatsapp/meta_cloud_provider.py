"""Meta WhatsApp Business Platform (Cloud API) Adapter."""

from datetime import datetime, timezone
import hashlib
import hmac
import logging
from typing import Any, Dict, List, Optional

import httpx

from app.schemas.customer import normalize_phone_e164
from app.services.whatsapp.provider import (
    InteractiveButton,
    NormalizedInboundMessage,
    NormalizedStatusUpdate,
    NormalizedWebhookEvent,
    OutboundSendResult,
    WhatsAppProvider,
)

logger = logging.getLogger(__name__)


def _parse_meta_timestamp(raw_ts: Any) -> datetime:
    try:
        return datetime.fromtimestamp(int(raw_ts), tz=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _safe_phone(raw_phone: Optional[str]) -> str:
    if not raw_phone:
        return ""
    try:
        return normalize_phone_e164(str(raw_phone))
    except Exception:
        cleaned = "".join(ch for ch in str(raw_phone) if ch.isdigit())
        return f"+{cleaned}" if cleaned else str(raw_phone)


class MetaCloudWhatsAppProvider(WhatsAppProvider):
    """
    Adapter for Meta WhatsApp Business Platform Cloud API.
    Gracefully flags missing credentials without inventing tokens or failing imports.
    """

    provider_name = "meta_cloud"

    def __init__(
        self,
        access_token: str = "",
        default_phone_number_id: str = "",
        app_secret: str = "",
        verify_token: str = "",
        api_version: str = "v21.0",
        timeout_seconds: float = 15.0,
    ):
        self.access_token = (access_token or "").strip()
        self.default_phone_number_id = (default_phone_number_id or "").strip()
        self.app_secret = (app_secret or "").strip()
        self.verify_token = (verify_token or "").strip()
        self.api_version = (api_version or "v21.0").strip()
        self.timeout_seconds = timeout_seconds

    def is_configured(self, phone_number_id: Optional[str] = None) -> bool:
        pid = (phone_number_id or self.default_phone_number_id or "").strip()
        return bool(self.access_token and pid)

    def verify_webhook_handshake(
        self,
        mode: Optional[str],
        verify_token: Optional[str],
        challenge: Optional[str],
    ) -> Optional[str]:
        if mode != "subscribe" or not verify_token or not challenge or not self.verify_token:
            return None
        if hmac.compare_digest(verify_token.strip(), self.verify_token):
            return str(challenge)
        return None

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature_header: Optional[str],
    ) -> bool:
        if not self.app_secret or not signature_header:
            return False
        sig = signature_header.strip()
        if not sig.startswith("sha256="):
            return False
        provided_hex = sig.split("sha256=", 1)[1].strip().lower()
        expected_hex = hmac.new(
            self.app_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest().lower()
        return hmac.compare_digest(provided_hex, expected_hex)

    def parse_webhook_payload(self, payload: Dict[str, Any]) -> NormalizedWebhookEvent:
        """Parses Meta Cloud API entry -> changes -> value.messages / value.statuses."""
        inbound_messages: List[NormalizedInboundMessage] = []
        status_updates: List[NormalizedStatusUpdate] = []

        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                metadata = value.get("metadata") or {}
                phone_number_id = metadata.get("phone_number_id")

                # Contact lookup map {wa_id: profile_name}
                contacts_map: Dict[str, str] = {}
                for c in value.get("contacts") or []:
                    wa_id = c.get("wa_id")
                    profile_name = (c.get("profile") or {}).get("name")
                    if wa_id and profile_name:
                        contacts_map[str(wa_id)] = str(profile_name)

                # Parse Inbound Messages
                for msg in value.get("messages") or []:
                    raw_from = msg.get("from", "")
                    from_e164 = _safe_phone(raw_from)
                    msg_id = str(msg.get("id") or "")
                    if not msg_id or not from_e164:
                        continue

                    m_type = str(msg.get("type") or "unknown")
                    body_text: Optional[str] = None
                    reply_id: Optional[str] = None
                    reply_title: Optional[str] = None
                    media_info: Optional[Dict[str, Any]] = None

                    if m_type == "text":
                        body_text = (msg.get("text") or {}).get("body")
                    elif m_type == "interactive":
                        inter = msg.get("interactive") or {}
                        i_type = inter.get("type")
                        if i_type == "button_reply":
                            br = inter.get("button_reply") or {}
                            reply_id = br.get("id")
                            reply_title = br.get("title")
                            body_text = reply_title
                        elif i_type == "list_reply":
                            lr = inter.get("list_reply") or {}
                            reply_id = lr.get("id")
                            reply_title = lr.get("title")
                            body_text = reply_title
                    elif m_type == "button":
                        btn = msg.get("button") or {}
                        reply_id = btn.get("payload")
                        reply_title = btn.get("text")
                        body_text = reply_title
                        m_type = "interactive"
                    elif m_type in ("image", "audio", "video", "document"):
                        m_obj = msg.get(m_type) or {}
                        media_info = {
                            "media_id": m_obj.get("id"),
                            "mime_type": m_obj.get("mime_type"),
                            "sha256": m_obj.get("sha256"),
                            "caption": m_obj.get("caption"),
                            "unsupported_notice": "Media received safely; text messages are supported.",
                        }
                        body_text = m_obj.get("caption")
                    elif m_type == "location":
                        loc = msg.get("location") or {}
                        media_info = {
                            "latitude": loc.get("latitude"),
                            "longitude": loc.get("longitude"),
                            "name": loc.get("name"),
                        }
                    else:
                        m_type = "unknown"

                    inbound_messages.append(
                        NormalizedInboundMessage(
                            wa_message_id=msg_id,
                            from_phone_e164=from_e164,
                            contact_name=contacts_map.get(str(raw_from)),
                            phone_number_id=phone_number_id,
                            timestamp=_parse_meta_timestamp(msg.get("timestamp")),
                            msg_type=m_type,
                            body=body_text,
                            interactive_reply_id=reply_id,
                            interactive_reply_title=reply_title,
                            media=media_info,
                        )
                    )

                # Parse Delivery Status Callbacks
                for st in value.get("statuses") or []:
                    st_id = str(st.get("id") or "")
                    st_status = str(st.get("status") or "").lower()
                    if not st_id or st_status not in ("sent", "delivered", "read", "failed"):
                        continue

                    err_code: Optional[str] = None
                    err_msg: Optional[str] = None
                    errors = st.get("errors") or []
                    if errors and isinstance(errors[0], dict):
                        err_code = str(errors[0].get("code") or "")
                        err_msg = str(errors[0].get("title") or errors[0].get("message") or "")

                    status_updates.append(
                        NormalizedStatusUpdate(
                            wa_message_id=st_id,
                            recipient_phone_e164=_safe_phone(st.get("recipient_id")),
                            phone_number_id=phone_number_id,
                            status=st_status,
                            timestamp=_parse_meta_timestamp(st.get("timestamp")),
                            error_code=err_code or None,
                            error_message=err_msg or None,
                        )
                    )

        return NormalizedWebhookEvent(
            provider=self.provider_name,
            messages=inbound_messages,
            statuses=status_updates,
        )

    async def _post_messages(
        self,
        payload: Dict[str, Any],
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        pid = (phone_number_id or self.default_phone_number_id or "").strip()
        if not self.access_token or not pid:
            return OutboundSendResult(
                success=False,
                provider=self.provider_name,
                status="failed",
                is_retryable=False,
                error_code="PROVIDER_NOT_CONFIGURED",
                error_message="Meta WhatsApp access token or phone_number_id is not configured.",
            )

        url = f"https://graph.facebook.com/{self.api_version}/{pid}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(url, headers=headers, json=payload)

            data = resp.json() if resp.content else {}
            if 200 <= resp.status_code < 300:
                messages = data.get("messages") or []
                wa_id = messages[0].get("id") if messages else None
                return OutboundSendResult(
                    success=True,
                    provider=self.provider_name,
                    wa_message_id=wa_id,
                    status="sent",
                    raw_response={"status_code": resp.status_code, "message_id": wa_id},
                )

            err_obj = data.get("error") or {}
            err_code = str(err_obj.get("code") or resp.status_code)
            err_msg = str(err_obj.get("message") or f"Meta API HTTP {resp.status_code}")
            # Transient rate-limit (429 / Meta 130429 / 131056) or 5xx errors are retryable
            retryable = resp.status_code == 429 or resp.status_code >= 500 or err_code in {"130429", "131056", "2"}
            return OutboundSendResult(
                success=False,
                provider=self.provider_name,
                status="failed",
                is_retryable=retryable,
                error_code=err_code,
                error_message=err_msg,
                raw_response={"status_code": resp.status_code, "error_code": err_code},
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            return OutboundSendResult(
                success=False,
                provider=self.provider_name,
                status="failed",
                is_retryable=True,
                error_code="NETWORK_TIMEOUT",
                error_message=f"Transient transport error calling Meta Cloud API: {type(exc).__name__}",
            )

    async def send_text(
        self,
        to_phone_e164: str,
        body: str,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_phone_e164.lstrip("+"),
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }
        return await self._post_messages(payload, phone_number_id=phone_number_id)

    async def send_template(
        self,
        to_phone_e164: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[List[Dict[str, Any]]] = None,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        tpl_obj: Dict[str, Any] = {
            "name": template_name,
            "language": {"code": language_code},
        }
        if components:
            tpl_obj["components"] = components
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_phone_e164.lstrip("+"),
            "type": "template",
            "template": tpl_obj,
        }
        return await self._post_messages(payload, phone_number_id=phone_number_id)

    async def send_interactive(
        self,
        to_phone_e164: str,
        body_text: str,
        buttons: List[InteractiveButton],
        header_text: Optional[str] = None,
        footer_text: Optional[str] = None,
        phone_number_id: Optional[str] = None,
    ) -> OutboundSendResult:
        interactive_obj: Dict[str, Any] = {
            "type": "button",
            "body": {"text": body_text},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": b.id, "title": b.title[:20]}}
                    for b in buttons[:3]
                ]
            },
        }
        if header_text:
            interactive_obj["header"] = {"type": "text", "text": header_text[:60]}
        if footer_text:
            interactive_obj["footer"] = {"type": "text", "text": footer_text[:60]}

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_phone_e164.lstrip("+"),
            "type": "interactive",
            "interactive": interactive_obj,
        }
        return await self._post_messages(payload, phone_number_id=phone_number_id)

    async def mark_as_read(
        self,
        wa_message_id: str,
        phone_number_id: Optional[str] = None,
    ) -> bool:
        res = await self._post_messages(
            {
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": wa_message_id,
            },
            phone_number_id=phone_number_id,
        )
        return res.success
