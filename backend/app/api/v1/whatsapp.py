"""WhatsApp Integration Webhooks, Diagnostics, Outbound Dispatch & Sandbox Simulation Endpoints."""

from datetime import datetime, timezone
import json
import time
from typing import Any, Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import require_permission
from app.core.errors import AppException, NotFoundError
from app.db.session import get_db
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.customer import normalize_phone_e164
from app.schemas.whatsapp import (
    WhatsAppConversationResponse,
    WhatsAppIntegrationStatusResponse,
    WhatsAppMessageResponse,
    WhatsAppSendRequest,
    WhatsAppSimulateInboundRequest,
    WhatsAppTemplateInfo,
)
from app.services.whatsapp.fake_provider import FakeWhatsAppProvider
from app.services.whatsapp.provider import InteractiveButton
from app.services.whatsapp.template_registry import list_registered_templates
from app.services.whatsapp.whatsapp_service import WhatsAppService, get_whatsapp_provider

webhook_router = APIRouter(prefix="/webhooks/whatsapp", tags=["WhatsApp Webhooks"])
whatsapp_router = APIRouter(tags=["WhatsApp Integration & Sandbox"])


@webhook_router.get("", response_class=PlainTextResponse)
async def verify_whatsapp_webhook(
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge"),
):
    """Meta Cloud API webhook verification handshake (echoes hub.challenge on valid token)."""
    challenge = WhatsAppService.verify_webhook_challenge(
        mode=hub_mode,
        verify_token=hub_verify_token,
        challenge=hub_challenge,
    )
    return PlainTextResponse(content=challenge, status_code=status.HTTP_200_OK)


@webhook_router.post("")
async def receive_whatsapp_webhook(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(None, alias="X-Hub-Signature-256"),
    db: AsyncSession = Depends(get_db),
):
    """
    Receives Meta WhatsApp Cloud API inbound messages and delivery status callbacks.
    Validates X-Hub-Signature-256 over raw request bytes and deduplicates retries idempotently.
    """
    raw_body = await request.body()
    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception:
        raise AppException("INVALID_JSON", "Malformed JSON webhook payload.", status_code=400)

    return await WhatsAppService.process_webhook(
        db=db,
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        payload=payload,
    )


@whatsapp_router.get("/whatsapp/status", response_model=WhatsAppIntegrationStatusResponse)
async def get_whatsapp_integration_status(
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Returns WhatsApp provider mode, credential readiness (never secret values), and telemetry counts."""
    return await WhatsAppService.get_integration_status(
        db=db,
        organization_id=user.organization_id,
    )


@whatsapp_router.get("/whatsapp/templates", response_model=List[WhatsAppTemplateInfo])
async def list_whatsapp_templates(
    user: UserSummary = Depends(require_permission("conversations.read")),
):
    """Lists registered WhatsApp utility/marketing/authentication templates and required variables."""
    return [WhatsAppTemplateInfo.model_validate(t.model_dump()) for t in list_registered_templates()]


@whatsapp_router.get("/branches/{branch_id}/conversations", response_model=List[WhatsAppConversationResponse])
async def list_branch_whatsapp_conversations(
    branch_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists branch WhatsApp conversations with 24h customer-service window indicator."""
    from app.core.cache import cached_fetch

    async def _load() -> List[WhatsAppConversationResponse]:
        br_res = await db.execute(
            select(Branch).where(Branch.id == branch_id, Branch.organization_id == user.organization_id)
        )
        if not br_res.scalar_one_or_none():
            raise NotFoundError(f"Branch '{branch_id}' not found.")
        return await WhatsAppService.list_branch_conversations(
            db=db,
            organization_id=user.organization_id,
            branch_id=branch_id,
            limit=limit,
        )

    return await cached_fetch(db, f"inbox:convs:{user.organization_id}:{branch_id}:{limit}", 15.0, _load)


@whatsapp_router.get("/conversations/{conversation_id}/messages", response_model=List[WhatsAppMessageResponse])
async def list_whatsapp_conversation_messages(
    conversation_id: uuid.UUID,
    limit: int = Query(100, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists persisted inbound & outbound WhatsApp messages with status tracking."""
    return await WhatsAppService.list_conversation_messages(
        db=db,
        organization_id=user.organization_id,
        conversation_id=conversation_id,
        limit=limit,
    )


@whatsapp_router.post("/whatsapp/send", response_model=WhatsAppMessageResponse, status_code=status.HTTP_201_CREATED)
async def send_whatsapp_message(
    data: WhatsAppSendRequest,
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """Dispatches a template, text, or interactive message honoring the 24-hour window and retry rules."""
    buttons = [InteractiveButton(id=b.id, title=b.title) for b in data.buttons]
    msg = await WhatsAppService.send_message(
        db=db,
        organization_id=user.organization_id,
        branch_id=data.branch_id,
        to_phone=data.to_phone,
        msg_type=data.msg_type,
        body=data.body,
        template_key=data.template_key,
        template_vars=data.template_vars,
        language_code=data.language_code,
        buttons=buttons,
        header_text=data.header_text,
        footer_text=data.footer_text,
        idempotency_key=data.idempotency_key,
    )
    return WhatsAppMessageResponse.model_validate(msg)


@whatsapp_router.post("/whatsapp/sandbox/simulate-webhook")
async def simulate_whatsapp_webhook(
    data: WhatsAppSimulateInboundRequest,
    trigger_ai: bool = Query(
        False,
        description="When true, executes the Step 19 read-only AI receptionist turn after inbound webhook processing.",
    ),
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Sandbox-only endpoint constructing a signed Meta-formatted webhook payload and
    executing the real HMAC verification, parsing, deduplication, and persistence pipeline.
    Disabled automatically when WHATSAPP_PROVIDER='meta_cloud'.
    """
    settings = get_settings()
    if (settings.WHATSAPP_PROVIDER or "fake").strip().lower() == "meta_cloud":
        raise AppException(
            code="SANDBOX_DISABLED",
            message="Webhook simulation is disabled in live Meta Cloud mode.",
            status_code=403,
        )

    adapter = get_whatsapp_provider()
    if not isinstance(adapter, FakeWhatsAppProvider):
        adapter = FakeWhatsAppProvider(
            app_secret=settings.WHATSAPP_APP_SECRET or "dev-wa-app-secret-123",
            verify_token=settings.WHATSAPP_VERIFY_TOKEN or "dev-wa-webhook-verify-token",
        )

    phone_number_id = data.phone_number_id
    if not phone_number_id and data.branch_id:
        br_res = await db.execute(
            select(Branch).where(Branch.id == data.branch_id, Branch.organization_id == user.organization_id)
        )
        br = br_res.scalar_one_or_none()
        if br:
            phone_number_id = br.whatsapp_phone_number_id or "sandbox_phone_number_id"

    ts_str = str(int(time.time()))
    from_e164 = normalize_phone_e164(data.from_phone)
    wa_digits = from_e164.lstrip("+")

    value_block: Dict[str, Any] = {
        "messaging_product": "whatsapp",
        "metadata": {
            "display_phone_number": "+919000000000",
            "phone_number_id": phone_number_id or "sandbox_phone_number_id",
        },
    }

    if data.simulate_status_only:
        status_item: Dict[str, Any] = {
            "id": data.target_wa_message_id or f"wamid.fake.{uuid.uuid4().hex[:12]}",
            "status": data.simulate_status_only,
            "timestamp": ts_str,
            "recipient_id": wa_digits,
        }
        if data.simulate_status_only == "failed":
            status_item["errors"] = [
                {
                    "code": data.error_code or "131026",
                    "title": data.error_message or "Simulated delivery failure",
                }
            ]
        value_block["statuses"] = [status_item]
    else:
        msg_id = data.wa_message_id or f"wamid.in.{uuid.uuid4().hex[:14]}"
        msg_obj: Dict[str, Any] = {
            "from": wa_digits,
            "id": msg_id,
            "timestamp": ts_str,
            "type": data.msg_type,
        }
        if data.msg_type == "text":
            msg_obj["text"] = {"body": data.body or "Hello, testing WhatsApp sandbox!"}
        elif data.msg_type == "interactive":
            msg_obj["interactive"] = {
                "type": "button_reply",
                "button_reply": {
                    "id": data.interactive_reply_id or "confirm_slot",
                    "title": (data.body or "Confirm")[:20],
                },
            }
        else:
            msg_obj[data.msg_type] = {
                "id": f"media_{uuid.uuid4().hex[:8]}",
                "mime_type": "image/jpeg" if data.msg_type == "image" else "application/octet-stream",
                "caption": data.body,
            }

        value_block["contacts"] = [
            {"profile": {"name": data.contact_name or "Sandbox Guest"}, "wa_id": wa_digits}
        ]
        value_block["messages"] = [msg_obj]

    payload = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "waba_sandbox", "changes": [{"field": "messages", "value": value_block}]}],
    }
    raw_body = json.dumps(payload).encode("utf-8")
    signature = adapter.sign_payload(raw_body)

    result = await WhatsAppService.process_webhook(
        db=db,
        raw_body=raw_body,
        signature_header=signature,
        payload=payload,
        provider=adapter,
    )

    ai_turn = None
    if trigger_ai and not data.simulate_status_only and data.branch_id:
        from app.services.ai.receptionist_graph import ReceptionistService

        ai_turn = (
            await ReceptionistService.handle_turn(
                db=db,
                organization_id=user.organization_id,
                branch_id=data.branch_id,
                from_phone=from_e164,
                message_text=data.body or "Hello",
                msg_type=data.msg_type,
                idempotency_key=f"wa_sim:{data.wa_message_id}" if data.wa_message_id else None,
                send_whatsapp_reply=True,
                whatsapp_provider=adapter,
            )
        ).model_dump(mode="json")

    return {"simulated": True, **result, "ai_turn": ai_turn}
