"""WhatsApp Integration Service: Webhook Deduplication, 24h Window, Retries & Status Tracking."""

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import logging
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.customer import Customer
from app.models.payment import WebhookEvent
from app.models.tenancy import Branch
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.schemas.customer import normalize_phone_e164
from app.schemas.whatsapp import (
    WhatsAppConversationResponse,
    WhatsAppIntegrationStatusResponse,
    WhatsAppMessageResponse,
)
from app.services.settings_service import SettingsService
from app.services.whatsapp.fake_provider import FakeWhatsAppProvider
from app.services.whatsapp.meta_cloud_provider import MetaCloudWhatsAppProvider
from app.services.whatsapp.provider import (
    InteractiveButton,
    NormalizedInboundMessage,
    NormalizedStatusUpdate,
    OutboundSendResult,
    WhatsAppProvider,
    mask_phone_for_log,
    redact_webhook_payload_for_storage,
)
from app.services.whatsapp.template_registry import (
    list_registered_templates,
    validate_and_build_components,
)

logger = logging.getLogger(__name__)

# Status progression ranking to protect against out-of-order status webhooks
WA_STATUS_RANK = {
    "queued": 0,
    "sent": 1,
    "delivered": 2,
    "failed": 2,
    "read": 3,
    "received": 3,
}

OPT_OUT_KEYWORDS = {"stop", "unsubscribe", "stop promo", "optout", "opt-out", "cancel promo"}
OPT_IN_KEYWORDS = {"start", "subscribe", "optin", "opt-in"}


def get_whatsapp_provider() -> WhatsAppProvider:
    """Resolves configured WhatsApp provider adapter without inventing credentials."""
    settings = get_settings()
    provider_mode = (settings.WHATSAPP_PROVIDER or "fake").strip().lower()
    if provider_mode in ("meta_cloud", "cloud_api"):
        return MetaCloudWhatsAppProvider(
            access_token=settings.WHATSAPP_ACCESS_TOKEN,
            default_phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID,
            app_secret=settings.WHATSAPP_APP_SECRET,
            verify_token=settings.WHATSAPP_VERIFY_TOKEN,
            api_version=settings.WHATSAPP_API_VERSION,
        )
    return FakeWhatsAppProvider(
        app_secret=settings.WHATSAPP_APP_SECRET or "dev-wa-app-secret-123",
        verify_token=settings.WHATSAPP_VERIFY_TOKEN or "dev-wa-webhook-verify-token",
    )


class WhatsAppService:
    """Handles webhook verification, idempotent inbound persistence, outbound dispatch & status tracking."""

    @staticmethod
    def verify_webhook_challenge(
        mode: Optional[str],
        verify_token: Optional[str],
        challenge: Optional[str],
        provider: Optional[WhatsAppProvider] = None,
    ) -> str:
        adapter = provider or get_whatsapp_provider()
        verified = adapter.verify_webhook_handshake(mode, verify_token, challenge)
        if verified is None:
            logger.warning("WhatsApp webhook verification handshake rejected (invalid mode or verify_token).")
            raise AppException(
                code="WEBHOOK_VERIFY_FAILED",
                message="Invalid WhatsApp webhook verification token or mode.",
                status_code=403,
            )
        logger.info("WhatsApp webhook verification handshake succeeded for provider=%s", adapter.provider_name)
        return verified

    @staticmethod
    async def _resolve_branch_for_phone_number_id(
        db: AsyncSession,
        phone_number_id: Optional[str],
    ) -> Optional[Branch]:
        if phone_number_id:
            res = await db.execute(
                select(Branch).where(
                    Branch.whatsapp_phone_number_id == phone_number_id,
                    Branch.is_active.is_(True),
                    Branch.deleted_at.is_(None),
                )
            )
            branch = res.scalar_one_or_none()
            if branch:
                return branch

        # Fallback only if global default phone_number_id matches or sandbox default single active branch
        settings = get_settings()
        if (settings.WHATSAPP_PROVIDER or "fake").lower() == "fake" or (
            phone_number_id and phone_number_id == settings.WHATSAPP_PHONE_NUMBER_ID
        ):
            fallback_res = await db.execute(
                select(Branch)
                .where(Branch.is_active.is_(True), Branch.deleted_at.is_(None))
                .order_by(Branch.created_at.asc())
                .limit(1)
            )
            return fallback_res.scalar_one_or_none()
        return None

    @staticmethod
    async def _get_or_create_customer(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        phone_e164: str,
        contact_name: Optional[str],
        now_utc: datetime,
    ) -> Customer:
        res = await db.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.phone_e164 == phone_e164,
                Customer.deleted_at.is_(None),
            )
        )
        cust = res.scalar_one_or_none()
        if cust:
            if not cust.whatsapp_opt_in:
                cust.whatsapp_opt_in = True
            return cust

        masked_suffix = phone_e164[-4:] if len(phone_e164) >= 4 else "0000"
        cust = Customer(
            id=generate_uuid(),
            organization_id=organization_id,
            full_name=(contact_name or f"WhatsApp Client {masked_suffix}").strip()[:150],
            phone_e164=phone_e164,
            source="whatsapp",
            whatsapp_opt_in=True,
            preferred_branch_id=branch_id,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(cust)
        await db.flush()
        return cust

    @staticmethod
    async def _get_or_create_conversation(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        wa_phone: str,
        customer_id: Optional[uuid.UUID] = None,
        phone_number_id: Optional[str] = None,
        kind: str = "customer",
    ) -> WhatsAppConversation:
        res = await db.execute(
            select(WhatsAppConversation).where(
                WhatsAppConversation.branch_id == branch_id,
                WhatsAppConversation.wa_phone == wa_phone,
            )
        )
        conv = res.scalar_one_or_none()
        if conv:
            if customer_id and not conv.customer_id:
                conv.customer_id = customer_id
            if phone_number_id and not conv.phone_number_id:
                conv.phone_number_id = phone_number_id
            return conv

        now_utc = datetime.now(timezone.utc)
        conv = WhatsAppConversation(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=branch_id,
            customer_id=customer_id,
            wa_phone=wa_phone,
            phone_number_id=phone_number_id,
            kind=kind,
            status="bot",
            state={},
            unread_count=0,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(conv)
        await db.flush()
        return conv

    @staticmethod
    async def _detect_conversation_kind(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        phone_e164: str,
    ) -> str:
        effective = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=branch_id
        )
        allow_list = effective.get("whatsapp.owner_allow_list") or []
        normalized_allow = set()
        for num in allow_list:
            try:
                normalized_allow.add(normalize_phone_e164(str(num)))
            except Exception:
                pass
        return "owner" if phone_e164 in normalized_allow else "customer"

    @staticmethod
    async def _record_webhook_event(
        db: AsyncSession,
        provider_name: str,
        event_id: str,
        event_type: str,
        signature_valid: bool,
        status: str,
        payload: Dict[str, Any],
        error_message: Optional[str] = None,
    ) -> WebhookEvent:
        now_utc = datetime.now(timezone.utc)
        ev = WebhookEvent(
            id=generate_uuid(),
            provider=f"whatsapp_{provider_name}",
            event_id=event_id[:150],
            event_type=event_type[:100],
            signature_valid=signature_valid,
            status=status,
            payload=redact_webhook_payload_for_storage(payload),
            error_message=error_message,
            processed_at=now_utc if status == "processed" else None,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(ev)
        await db.flush()
        return ev

    @staticmethod
    async def process_webhook(
        db: AsyncSession,
        raw_body: bytes,
        signature_header: Optional[str],
        payload: Dict[str, Any],
        provider: Optional[WhatsAppProvider] = None,
    ) -> Dict[str, Any]:
        """
        Verifies Meta HMAC signature over raw bytes, parses inbound messages and delivery
        status callbacks, deduplicates retries, updates 24h windows & marketing opt-outs,
        and logs strictly PII-redacted metadata.
        """
        adapter = provider or get_whatsapp_provider()
        provider_key = f"whatsapp_{adapter.provider_name}"
        now_utc = datetime.now(timezone.utc)

        if not adapter.verify_webhook_signature(raw_body, signature_header):
            digest = hashlib.sha256(raw_body).hexdigest()[:24]
            await WhatsAppService._record_webhook_event(
                db=db,
                provider_name=adapter.provider_name,
                event_id=f"invalid:{digest}:{int(now_utc.timestamp())}",
                event_type="whatsapp.invalid_signature",
                signature_valid=False,
                status="rejected_invalid_signature",
                payload=payload if isinstance(payload, dict) else {},
                error_message="Missing or invalid X-Hub-Signature-256 header.",
            )
            await db.commit()
            logger.warning("Rejected WhatsApp webhook due to invalid signature (provider=%s)", adapter.provider_name)
            raise AppException(
                code="INVALID_WEBHOOK_SIGNATURE",
                message="Invalid WhatsApp webhook signature.",
                status_code=403,
            )

        parsed = adapter.parse_webhook_payload(payload)
        messages_processed = 0
        statuses_processed = 0
        duplicates_ignored = 0
        opt_outs_processed = 0
        pending_ai_turns: List[Dict[str, Any]] = []

        # 1. Process Inbound Messages (deduplicated by wa_message_id)
        for msg in parsed.messages:
            event_id = f"msg:{msg.wa_message_id}"
            dup_ev = await db.execute(
                select(WebhookEvent.id).where(
                    WebhookEvent.provider == provider_key,
                    WebhookEvent.event_id == event_id,
                )
            )
            dup_msg = await db.execute(
                select(WhatsAppMessage.id).where(
                    WhatsAppMessage.wa_message_id == msg.wa_message_id
                )
            )
            if dup_ev.scalar_one_or_none() or dup_msg.scalar_one_or_none():
                duplicates_ignored += 1
                logger.info("Ignored duplicate inbound WhatsApp message wa_message_id=%s", msg.wa_message_id)
                continue

            branch = await WhatsAppService._resolve_branch_for_phone_number_id(db, msg.phone_number_id)
            if not branch:
                await WhatsAppService._record_webhook_event(
                    db=db,
                    provider_name=adapter.provider_name,
                    event_id=event_id,
                    event_type="whatsapp.inbound.unmapped_branch",
                    signature_valid=True,
                    status="flagged",
                    payload={"wa_message_id": msg.wa_message_id, "phone_number_id": msg.phone_number_id},
                    error_message="No active salon branch mapped to phone_number_id.",
                )
                logger.warning("Flagged WhatsApp inbound for unmapped phone_number_id=%s", msg.phone_number_id)
                continue

            customer = await WhatsAppService._get_or_create_customer(
                db=db,
                organization_id=branch.organization_id,
                branch_id=branch.id,
                phone_e164=msg.from_phone_e164,
                contact_name=msg.contact_name,
                now_utc=now_utc,
            )

            # Marketing Opt-Out / Opt-In keyword compliance (Section 16.8)
            normalized_body = (msg.body or "").strip().lower()
            if normalized_body in OPT_OUT_KEYWORDS:
                customer.marketing_opt_in = False
                customer.marketing_opt_out_at = now_utc
                opt_outs_processed += 1
                if isinstance(db, AsyncSession) and customer.id:
                    try:
                        from app.services.marketing.retention_service import RetentionService

                        await RetentionService.cancel_marketing_on_opt_out(
                            db=db,
                            organization_id=branch.organization_id,
                            customer_id=customer.id,
                            as_of=now_utc,
                        )
                    except Exception:
                        pass
            elif normalized_body in OPT_IN_KEYWORDS:
                customer.marketing_opt_in = True
                customer.marketing_opt_in_at = now_utc

            kind = await WhatsAppService._detect_conversation_kind(
                db=db,
                organization_id=branch.organization_id,
                branch_id=branch.id,
                phone_e164=msg.from_phone_e164,
            )

            conv = await WhatsAppService._get_or_create_conversation(
                db=db,
                organization_id=branch.organization_id,
                branch_id=branch.id,
                wa_phone=msg.from_phone_e164,
                customer_id=customer.id,
                phone_number_id=msg.phone_number_id,
                kind=kind,
            )
            if not conv.last_inbound_at or msg.timestamp > conv.last_inbound_at:
                conv.last_inbound_at = msg.timestamp

            preview_text = msg.body or (f"[{msg.msg_type}]" if msg.msg_type != "text" else "[message]")
            conv.last_message_preview = preview_text[:250]
            conv.unread_count = (conv.unread_count or 0) + 1
            conv_state = dict(conv.state or {})
            conv_state["last_processed_message_id"] = msg.wa_message_id
            conv_state["whatsapp_number"] = conv.wa_phone
            conv_state["branch_id"] = str(conv.branch_id)
            if conv.customer_id:
                conv_state["customer_id"] = str(conv.customer_id)
            conv.state = conv_state
            conv.updated_at = now_utc

            db_msg = WhatsAppMessage(
                id=generate_uuid(),
                organization_id=branch.organization_id,
                branch_id=branch.id,
                conversation_id=conv.id,
                direction="inbound",
                wa_message_id=msg.wa_message_id,
                msg_type=msg.msg_type,
                body=msg.body,
                media=msg.media,
                interactive_payload=(
                    {"reply_id": msg.interactive_reply_id, "reply_title": msg.interactive_reply_title}
                    if msg.interactive_reply_id
                    else None
                ),
                status="received",
                created_at=msg.timestamp,
                updated_at=now_utc,
            )
            db.add(db_msg)

            await WhatsAppService._record_webhook_event(
                db=db,
                provider_name=adapter.provider_name,
                event_id=event_id,
                event_type=f"whatsapp.inbound.{msg.msg_type}",
                signature_valid=True,
                status="processed",
                payload={
                    "wa_message_id": msg.wa_message_id,
                    "from": msg.from_phone_e164,
                    "phone_number_id": msg.phone_number_id,
                    "msg_type": msg.msg_type,
                    "branch_id": str(branch.id),
                },
            )
            messages_processed += 1
            if (
                adapter.provider_name == "meta_cloud"
                and normalized_body not in OPT_OUT_KEYWORDS
                and normalized_body not in OPT_IN_KEYWORDS
                and msg.msg_type in ("text", "interactive")
            ):
                inbound_text = (msg.interactive_reply_title or msg.body or "").strip()
                if inbound_text:
                    pending_ai_turns.append(
                        {
                            "organization_id": branch.organization_id,
                            "branch_id": branch.id,
                            "from_phone": msg.from_phone_e164,
                            "message_text": inbound_text,
                            "msg_type": msg.msg_type,
                            "conversation_id": conv.id,
                            "idempotency_key": f"wa-ai:{msg.wa_message_id}",
                        }
                    )
            logger.info(
                "Persisted inbound WhatsApp message wa_message_id=%s branch=%s sender=%s type=%s",
                msg.wa_message_id,
                branch.id,
                mask_phone_for_log(msg.from_phone_e164),
                msg.msg_type,
            )

        # 2. Process Delivery Status Updates (deduplicated & monotonic)
        for st in parsed.statuses:
            event_id = f"status:{st.wa_message_id}:{st.status}"
            dup_ev = await db.execute(
                select(WebhookEvent.id).where(
                    WebhookEvent.provider == provider_key,
                    WebhookEvent.event_id == event_id,
                )
            )
            if dup_ev.scalar_one_or_none():
                duplicates_ignored += 1
                continue

            msg_res = await db.execute(
                select(WhatsAppMessage).where(WhatsAppMessage.wa_message_id == st.wa_message_id)
            )
            target_msg = msg_res.scalar_one_or_none()

            if not target_msg:
                await WhatsAppService._record_webhook_event(
                    db=db,
                    provider_name=adapter.provider_name,
                    event_id=event_id,
                    event_type=f"whatsapp.status.{st.status}",
                    signature_valid=True,
                    status="flagged",
                    payload={"wa_message_id": st.wa_message_id, "status": st.status},
                    error_message="Status callback referenced unknown wa_message_id.",
                )
                continue

            curr_rank = WA_STATUS_RANK.get(target_msg.status, 0)
            new_rank = WA_STATUS_RANK.get(st.status, 0)
            if new_rank < curr_rank or (target_msg.status == "read" and st.status in ("sent", "delivered")):
                await WhatsAppService._record_webhook_event(
                    db=db,
                    provider_name=adapter.provider_name,
                    event_id=event_id,
                    event_type=f"whatsapp.status.{st.status}",
                    signature_valid=True,
                    status="ignored_out_of_order",
                    payload={"wa_message_id": st.wa_message_id, "status": st.status, "current": target_msg.status},
                )
                duplicates_ignored += 1
                continue

            target_msg.status = st.status
            if st.status == "sent" and not target_msg.sent_at:
                target_msg.sent_at = st.timestamp
            elif st.status == "delivered":
                target_msg.delivered_at = st.timestamp
            elif st.status == "read":
                if not target_msg.delivered_at:
                    target_msg.delivered_at = st.timestamp
                target_msg.read_at = st.timestamp
            elif st.status == "failed":
                target_msg.failed_at = st.timestamp
                target_msg.error_code = st.error_code
                target_msg.error_message = st.error_message
            target_msg.updated_at = now_utc
            if isinstance(db, AsyncSession) and st.wa_message_id:
                try:
                    from app.services.notifications.notification_service import NotificationService

                    await NotificationService.sync_delivery_status(
                        db=db,
                        wa_message_id=st.wa_message_id,
                        new_status=st.status,
                        timestamp=st.timestamp,
                        error_code=st.error_code,
                        error_message=st.error_message,
                    )
                except Exception:
                    pass

            await WhatsAppService._record_webhook_event(
                db=db,
                provider_name=adapter.provider_name,
                event_id=event_id,
                event_type=f"whatsapp.status.{st.status}",
                signature_valid=True,
                status="processed",
                payload={
                    "wa_message_id": st.wa_message_id,
                    "status": st.status,
                    "error_code": st.error_code,
                },
            )
            statuses_processed += 1
            logger.info(
                "Updated WhatsApp message status wa_message_id=%s status=%s error_code=%s",
                st.wa_message_id,
                st.status,
                st.error_code or "none",
            )

        await db.commit()

        if pending_ai_turns and isinstance(db, AsyncSession):
            from app.services.ai.receptionist_graph import ReceptionistService

            for turn in pending_ai_turns:
                try:
                    await ReceptionistService.handle_turn(
                        db=db,
                        organization_id=turn["organization_id"],
                        branch_id=turn["branch_id"],
                        from_phone=turn["from_phone"],
                        message_text=turn["message_text"],
                        msg_type=turn["msg_type"],
                        conversation_id=turn["conversation_id"],
                        idempotency_key=turn["idempotency_key"],
                        send_whatsapp_reply=True,
                        whatsapp_provider=adapter,
                    )
                except Exception as ai_exc:
                    logger.warning(
                        "WhatsApp AI auto-reply failed for conv=%s: %s",
                        turn["conversation_id"],
                        ai_exc,
                    )

        return {
            "provider": adapter.provider_name,
            "messages_processed": messages_processed,
            "statuses_processed": statuses_processed,
            "duplicates_ignored": duplicates_ignored,
            "opt_outs_processed": opt_outs_processed,
        }

    @staticmethod
    async def send_message(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        to_phone: str,
        msg_type: str = "text",
        body: Optional[str] = None,
        template_key: Optional[str] = None,
        template_vars: Optional[Dict[str, Any]] = None,
        language_code: str = "en",
        buttons: Optional[List[InteractiveButton]] = None,
        header_text: Optional[str] = None,
        footer_text: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        provider: Optional[WhatsAppProvider] = None,
        max_retries: int = 3,
        retry_backoff_seconds: float = 0.05,
        as_of: Optional[datetime] = None,
    ) -> WhatsAppMessage:
        """
        Dispatches outbound WhatsApp messages with:
        1. Organization idempotency check
        2. 24-hour customer-service window enforcement for free-form/interactive sends
        3. Template validation & parameter ordering
        4. Bounded exponential-backoff retries for transient failures
        5. Persistent delivery/failure tracking without exposing customer PII in logs
        """
        now_utc = as_of or datetime.now(timezone.utc)
        normalized_phone = normalize_phone_e164(to_phone)

        # 1. Idempotency check
        if idempotency_key:
            idem_res = await db.execute(
                select(WhatsAppMessage).where(
                    WhatsAppMessage.organization_id == organization_id,
                    WhatsAppMessage.idempotency_key == idempotency_key,
                )
            )
            existing = idem_res.scalar_one_or_none()
            if existing:
                return existing

        # 2. Validate Branch & Conversation
        branch_res = await db.execute(
            select(Branch).where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        branch = branch_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Branch '{branch_id}' not found.")

        cust_res = await db.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.phone_e164 == normalized_phone,
                Customer.deleted_at.is_(None),
            )
        )
        customer = cust_res.scalar_one_or_none()

        conv = await WhatsAppService._get_or_create_conversation(
            db=db,
            organization_id=organization_id,
            branch_id=branch.id,
            wa_phone=normalized_phone,
            customer_id=customer.id if customer else None,
            phone_number_id=branch.whatsapp_phone_number_id,
        )

        # 3. 24-hour window check for session messages (free-form text & interactive)
        if msg_type in ("text", "interactive"):
            if not conv.last_inbound_at or (now_utc - conv.last_inbound_at) > timedelta(hours=24):
                raise AppException(
                    code="OUTSIDE_24H_WINDOW",
                    message=(
                        "Customer's 24-hour WhatsApp messaging window is closed. "
                        "Use an approved template message (`msg_type='template'`)."
                    ),
                    status_code=400,
                )

        resolved_template_name: Optional[str] = None
        components: List[Dict[str, Any]] = []
        preview_body = body

        if msg_type == "template":
            if not template_key:
                raise AppException("MISSING_TEMPLATE_KEY", "template_key is required when msg_type='template'.", 400)
            tpl_def, components = validate_and_build_components(template_key, template_vars or {})
            resolved_template_name = tpl_def.provider_name
            preview_body = f"[Template: {tpl_def.key}]"
        elif msg_type == "text":
            if not body or not body.strip():
                raise AppException("EMPTY_MESSAGE_BODY", "Message body cannot be empty.", 400)
            preview_body = body.strip()
        elif msg_type == "interactive":
            if not body or not buttons:
                raise AppException(
                    "INVALID_INTERACTIVE",
                    "Interactive message requires body text and 1-3 reply buttons.",
                    400,
                )
            preview_body = body.strip()
        else:
            raise AppException("UNSUPPORTED_MSG_TYPE", f"Unsupported outbound msg_type '{msg_type}'.", 400)

        msg_row = WhatsAppMessage(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=branch.id,
            conversation_id=conv.id,
            direction="outbound",
            idempotency_key=idempotency_key,
            msg_type=msg_type,
            body=preview_body,
            template_name=resolved_template_name,
            interactive_payload=(
                {"buttons": [b.model_dump() for b in buttons], "header": header_text, "footer": footer_text}
                if msg_type == "interactive" and buttons
                else None
            ),
            status="queued",
            retry_count=0,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(msg_row)
        await db.flush()

        # 4. Dispatch with exponential backoff retry on transient errors
        adapter = provider or get_whatsapp_provider()
        phone_number_id = branch.whatsapp_phone_number_id
        attempts = 0
        last_result: Optional[OutboundSendResult] = None

        while attempts <= max_retries:
            attempts += 1
            if msg_type == "template":
                last_result = await adapter.send_template(
                    to_phone_e164=normalized_phone,
                    template_name=resolved_template_name or "",
                    language_code=language_code,
                    components=components,
                    phone_number_id=phone_number_id,
                )
            elif msg_type == "interactive":
                last_result = await adapter.send_interactive(
                    to_phone_e164=normalized_phone,
                    body_text=preview_body or "",
                    buttons=buttons or [],
                    header_text=header_text,
                    footer_text=footer_text,
                    phone_number_id=phone_number_id,
                )
            else:
                last_result = await adapter.send_text(
                    to_phone_e164=normalized_phone,
                    body=preview_body or "",
                    phone_number_id=phone_number_id,
                )

            if last_result.success or not last_result.is_retryable or attempts > max_retries:
                break

            backoff = retry_backoff_seconds * (2 ** (attempts - 1))
            logger.warning(
                "Transient WhatsApp delivery failure msg_id=%s attempt=%s/%s code=%s; retrying in %.2fs",
                msg_row.id,
                attempts,
                max_retries + 1,
                last_result.error_code,
                backoff,
            )
            if backoff > 0:
                await asyncio.sleep(backoff)

        msg_row.retry_count = max(0, attempts - 1)
        if last_result and last_result.success:
            msg_row.status = "sent"
            msg_row.wa_message_id = last_result.wa_message_id
            msg_row.sent_at = datetime.now(timezone.utc)
            conv.last_message_preview = (preview_body or "")[:250]
            conv.updated_at = msg_row.sent_at
            logger.info(
                "Sent WhatsApp outbound message msg_id=%s wa_message_id=%s recipient=%s retries=%s",
                msg_row.id,
                msg_row.wa_message_id,
                mask_phone_for_log(normalized_phone),
                msg_row.retry_count,
            )
        else:
            msg_row.status = "failed"
            msg_row.failed_at = datetime.now(timezone.utc)
            msg_row.error_code = last_result.error_code if last_result else "SEND_FAILED"
            msg_row.error_message = last_result.error_message if last_result else "Unknown send failure"
            logger.error(
                "Failed WhatsApp outbound message msg_id=%s recipient=%s code=%s retries=%s",
                msg_row.id,
                mask_phone_for_log(normalized_phone),
                msg_row.error_code,
                msg_row.retry_count,
            )

        await db.commit()
        await db.refresh(msg_row)
        return msg_row

    @staticmethod
    async def list_branch_conversations(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        limit: int = 50,
    ) -> List[WhatsAppConversationResponse]:
        now_utc = datetime.now(timezone.utc)
        res = await db.execute(
            select(WhatsAppConversation)
            .options(selectinload(WhatsAppConversation.customer))
            .where(
                WhatsAppConversation.organization_id == organization_id,
                WhatsAppConversation.branch_id == branch_id,
            )
            .order_by(desc(WhatsAppConversation.updated_at))
            .limit(limit)
        )
        items: List[WhatsAppConversationResponse] = []
        for conv in res.scalars().all():
            win_until = conv.last_inbound_at + timedelta(hours=24) if conv.last_inbound_at else None
            within_24h = bool(win_until and win_until > now_utc)
            items.append(
                WhatsAppConversationResponse(
                    id=conv.id,
                    organization_id=conv.organization_id,
                    branch_id=conv.branch_id,
                    customer_id=conv.customer_id,
                    customer_name=conv.customer.full_name if conv.customer else None,
                    wa_phone=conv.wa_phone,
                    phone_number_id=conv.phone_number_id,
                    kind=conv.kind,
                    status=conv.status,
                    last_inbound_at=conv.last_inbound_at,
                    window_open_until=win_until,
                    is_within_24h_window=within_24h,
                    last_message_preview=conv.last_message_preview,
                    unread_count=conv.unread_count,
                    created_at=conv.created_at,
                    updated_at=conv.updated_at,
                )
            )
        return items

    @staticmethod
    async def list_conversation_messages(
        db: AsyncSession,
        organization_id: uuid.UUID,
        conversation_id: uuid.UUID,
        limit: int = 100,
    ) -> List[WhatsAppMessageResponse]:
        conv_res = await db.execute(
            select(WhatsAppConversation.id).where(
                WhatsAppConversation.id == conversation_id,
                WhatsAppConversation.organization_id == organization_id,
            )
        )
        if not conv_res.scalar_one_or_none():
            raise NotFoundError(f"Conversation '{conversation_id}' not found.")

        res = await db.execute(
            select(WhatsAppMessage)
            .where(WhatsAppMessage.conversation_id == conversation_id)
            .order_by(WhatsAppMessage.created_at.asc())
            .limit(limit)
        )
        return [WhatsAppMessageResponse.model_validate(m) for m in res.scalars().all()]

    @staticmethod
    async def get_integration_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
    ) -> WhatsAppIntegrationStatusResponse:
        settings = get_settings()
        provider_name = (settings.WHATSAPP_PROVIDER or "fake").strip().lower()
        sandbox_mode = provider_name != "meta_cloud"

        br_cnt_res = await db.execute(
            select(func.count(Branch.id)).where(
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
                Branch.whatsapp_phone_number_id.is_not(None),
                Branch.whatsapp_phone_number_id != "",
            )
        )
        branches_configured = br_cnt_res.scalar_one() or 0

        conv_cnt_res = await db.execute(
            select(func.count(WhatsAppConversation.id)).where(
                WhatsAppConversation.organization_id == organization_id
            )
        )
        total_convs = conv_cnt_res.scalar_one() or 0

        msg_cnt_res = await db.execute(
            select(func.count(WhatsAppMessage.id)).where(
                WhatsAppMessage.organization_id == organization_id
            )
        )
        total_msgs = msg_cnt_res.scalar_one() or 0

        ev_cnt_res = await db.execute(
            select(func.count(WebhookEvent.id)).where(
                WebhookEvent.provider.in_(["whatsapp_fake", "whatsapp_meta_cloud"])
            )
        )
        ev_cnt = ev_cnt_res.scalar_one() or 0

        setup_notes: List[str] = []
        if sandbox_mode:
            setup_notes.append("Running in safe sandbox mode (WHATSAPP_PROVIDER='fake'). Use sandbox endpoints to simulate inbound webhooks & delivery receipts.")
        if not settings.WHATSAPP_ACCESS_TOKEN:
            setup_notes.append("WHATSAPP_ACCESS_TOKEN is not configured yet (required for live Meta Cloud API outbound delivery).")
        if not settings.WHATSAPP_APP_SECRET:
            setup_notes.append("WHATSAPP_APP_SECRET is not configured yet (required for live Meta X-Hub-Signature-256 webhook verification).")
        if branches_configured == 0:
            setup_notes.append("No active branch has `whatsapp_phone_number_id` configured yet; sandbox falls back to the primary active branch.")

        return WhatsAppIntegrationStatusResponse(
            provider=provider_name,
            sandbox_mode=sandbox_mode,
            api_version=settings.WHATSAPP_API_VERSION,
            credentials_configured=bool(settings.WHATSAPP_ACCESS_TOKEN),
            app_secret_configured=bool(settings.WHATSAPP_APP_SECRET),
            verify_token_configured=bool(settings.WHATSAPP_VERIFY_TOKEN),
            phone_number_id_configured=bool(settings.WHATSAPP_PHONE_NUMBER_ID) or branches_configured > 0,
            webhook_url_path="/api/v1/webhooks/whatsapp",
            webhook_verify_url_path="/api/v1/webhooks/whatsapp",
            branches_configured_count=branches_configured,
            total_conversations=total_convs,
            total_messages=total_msgs,
            recent_webhook_events_count=ev_cnt,
            templates_registered_count=len(list_registered_templates()),
            setup_notes=setup_notes,
        )
