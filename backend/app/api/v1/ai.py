"""AI Receptionist Turn, Tool Audit Logs, Knowledge Articles & Human Takeover Endpoints."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_permission
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.db.session import get_db
from app.models.ai import (
    AIActionLog,
    AIPendingAction,
    ExecutiveBriefingRun,
    ExecutiveBriefingSchedule,
    KnowledgeArticle,
    OwnerAssistantPendingAction,
    OwnerAssistantSession,
)
from app.models.tenancy import Branch
from app.schemas.ai import (
    AIActionLogResponse,
    AIPendingActionResponse,
    AIReceptionistTurnRequest,
    AIReceptionistTurnResponse,
    BriefingGenerateRequest,
    BriefingRunResponse,
    BriefingScheduleResponse,
    BriefingScheduleUpsertRequest,
    KnowledgeArticleCreate,
    KnowledgeArticleResponse,
    OwnerActionConfirmRequest,
    OwnerAssistantChatRequest,
    OwnerAssistantChatResponse,
    OwnerAssistantPendingSummary,
    OwnerAssistantSessionResponse,
    ProcessBriefingsResponse,
)
from app.schemas.auth import UserSummary
from app.schemas.whatsapp import WhatsAppConversationResponse
from app.services.ai.owner_assistant_service import OwnerAssistantService
from app.services.ai.owner_tools import execute_confirmed_campaign_action
from app.services.ai.receptionist_graph import ReceptionistService

ai_router = APIRouter(tags=["AI Receptionist & Owner Business Assistant"])


async def require_owner_assistant_user(
    current_user: UserSummary = Depends(get_current_user),
) -> UserSummary:
    """Restricts AI Business Assistant routes strictly to authorized owners and branch managers."""
    OwnerAssistantService.assert_owner_or_manager(current_user)
    return current_user


@ai_router.post(
    "/ai/receptionist/turn",
    response_model=AIReceptionistTurnResponse,
)
async def run_ai_receptionist_turn(
    data: AIReceptionistTurnRequest,
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Executes one grounded AI receptionist turn for a branch/customer conversation.
    Read-only Step 19 mode: never invokes booking/cancellation/payment writes.
    """
    return await ReceptionistService.handle_turn(
        db=db,
        organization_id=user.organization_id,
        branch_id=data.branch_id,
        from_phone=data.from_phone,
        message_text=data.message_text,
        msg_type=data.msg_type,
        conversation_id=data.conversation_id,
        idempotency_key=data.idempotency_key,
        send_whatsapp_reply=data.send_whatsapp_reply,
    )


@ai_router.get(
    "/ai/pending-actions",
    response_model=List[AIPendingActionResponse],
)
async def list_ai_pending_actions(
    branch_id: Optional[uuid.UUID] = Query(None),
    conversation_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists two-step AI confirmation records (bookings, reschedules, cancellations)."""
    stmt = select(AIPendingAction).where(AIPendingAction.organization_id == user.organization_id)
    if branch_id:
        stmt = stmt.where(AIPendingAction.branch_id == branch_id)
    if conversation_id:
        stmt = stmt.where(AIPendingAction.conversation_id == conversation_id)
    if status_filter:
        stmt = stmt.where(AIPendingAction.status == status_filter)
    stmt = stmt.order_by(desc(AIPendingAction.created_at)).limit(limit)
    res = await db.execute(stmt)
    return [AIPendingActionResponse.model_validate(row) for row in res.scalars().all()]


@ai_router.get(
    "/ai/logs",
    response_model=List[AIActionLogResponse],
)
async def list_ai_action_logs(
    branch_id: Optional[uuid.UUID] = Query(None),
    conversation_id: Optional[uuid.UUID] = Query(None),
    actor_kind: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists recent AI tool invocations, validation statuses, latencies, and token counts."""
    if actor_kind == "owner_assistant":
        OwnerAssistantService.assert_owner_or_manager(user)
    elif not user.has_permission("conversations.read"):
        raise AppException(
            "PERMISSION_DENIED",
            "Missing required permission 'conversations.read'.",
            status_code=403,
        )

    stmt = select(AIActionLog).where(AIActionLog.organization_id == user.organization_id)
    if branch_id:
        stmt = stmt.where(AIActionLog.branch_id == branch_id)
    if conversation_id:
        stmt = stmt.where(AIActionLog.conversation_id == conversation_id)
    if actor_kind:
        stmt = stmt.where(AIActionLog.actor_kind == actor_kind)

    stmt = stmt.order_by(desc(AIActionLog.created_at)).limit(limit)
    res = await db.execute(stmt)
    return [AIActionLogResponse.model_validate(row) for row in res.scalars().all()]


@ai_router.get(
    "/ai/knowledge",
    response_model=List[KnowledgeArticleResponse],
)
async def list_knowledge_articles(
    branch_id: Optional[uuid.UUID] = Query(None),
    category: Optional[str] = Query(None),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists static, approved salon FAQs, aftercare instructions, and policy articles."""
    stmt = select(KnowledgeArticle).where(
        KnowledgeArticle.organization_id == user.organization_id
    )
    if branch_id:
        stmt = stmt.where(
            or_(
                KnowledgeArticle.branch_id.is_(None),
                KnowledgeArticle.branch_id == branch_id,
            )
        )
    if category:
        stmt = stmt.where(KnowledgeArticle.category == category)

    stmt = stmt.order_by(desc(KnowledgeArticle.updated_at)).limit(100)
    res = await db.execute(stmt)
    return [KnowledgeArticleResponse.model_validate(a) for a in res.scalars().all()]


@ai_router.post(
    "/ai/knowledge",
    response_model=KnowledgeArticleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge_article(
    data: KnowledgeArticleCreate,
    user: UserSummary = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates an approved salon knowledge article usable by the AI search_knowledge tool."""
    if data.branch_id:
        br = await db.execute(
            select(Branch.id).where(
                Branch.id == data.branch_id,
                Branch.organization_id == user.organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        if not br.scalar_one_or_none():
            raise NotFoundError(f"Branch '{data.branch_id}' not found.")

    now_utc = datetime.now(timezone.utc)
    article = KnowledgeArticle(
        id=generate_uuid(),
        organization_id=user.organization_id,
        branch_id=data.branch_id,
        title=data.title.strip(),
        category=data.category,
        content=data.content.strip(),
        keywords=[k.strip() for k in data.keywords if k.strip()],
        is_active=data.is_active,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(article)
    await db.commit()
    await db.refresh(article)
    return KnowledgeArticleResponse.model_validate(article)


@ai_router.put(
    "/ai/knowledge/{article_id}",
    response_model=KnowledgeArticleResponse,
)
async def update_knowledge_article(
    article_id: uuid.UUID,
    data: KnowledgeArticleCreate,
    user: UserSummary = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Updates an existing approved salon knowledge article."""
    res = await db.execute(
        select(KnowledgeArticle).where(
            KnowledgeArticle.id == article_id,
            KnowledgeArticle.organization_id == user.organization_id,
        )
    )
    article = res.scalar_one_or_none()
    if not article:
        raise NotFoundError(f"Knowledge article '{article_id}' not found.")

    article.branch_id = data.branch_id
    article.title = data.title.strip()
    article.category = data.category
    article.content = data.content.strip()
    article.keywords = [k.strip() for k in data.keywords if k.strip()]
    article.is_active = data.is_active
    article.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(article)
    return KnowledgeArticleResponse.model_validate(article)


def _to_conv_response(conv) -> WhatsAppConversationResponse:
    now_utc = datetime.now(timezone.utc)
    resp = WhatsAppConversationResponse.model_validate(conv)
    if conv.last_inbound_at:
        resp.window_open_until = conv.last_inbound_at + timedelta(hours=24)
        resp.is_within_24h_window = now_utc <= resp.window_open_until
    return resp


@ai_router.post(
    "/conversations/{conversation_id}/takeover",
    response_model=WhatsAppConversationResponse,
)
async def takeover_conversation(
    conversation_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """Assigns a WhatsApp conversation to human staff (`status='human'`) and pauses AI replies."""
    conv = await ReceptionistService.set_conversation_status(
        db=db,
        organization_id=user.organization_id,
        conversation_id=conversation_id,
        target_status="human",
        actor_user_id=user.id,
    )
    return _to_conv_response(conv)


@ai_router.post(
    "/conversations/{conversation_id}/handback",
    response_model=WhatsAppConversationResponse,
)
async def handback_conversation(
    conversation_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """Hands a WhatsApp conversation back to the AI receptionist (`status='bot'`)."""
    conv = await ReceptionistService.set_conversation_status(
        db=db,
        organization_id=user.organization_id,
        conversation_id=conversation_id,
        target_status="bot",
        actor_user_id=user.id,
    )
    return _to_conv_response(conv)


# ============================================================================
# STEP 28: OWNER / MANAGER AI BUSINESS ASSISTANT & EXECUTIVE BRIEFINGS
# ============================================================================


@ai_router.post(
    "/ai/assistant/chat",
    response_model=OwnerAssistantChatResponse,
)
async def owner_assistant_chat(
    data: OwnerAssistantChatRequest,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Executes one grounded AI Business Assistant turn for an authorized owner/manager.
    Enforces org/branch isolation, separates real DB metrics from suggestions, and requires
    explicit two-step confirmation before creating campaigns or promotional rules.
    """
    return await OwnerAssistantService.handle_chat(db=db, user=user, req=data)


@ai_router.post("/ai/assistant/chat/stream")
async def owner_assistant_chat_stream(
    data: OwnerAssistantChatRequest,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Streams an AI Business Assistant turn as Server-Sent Events (status, chunk, done, error)."""

    async def _event_stream():
        try:
            yield f"event: status\ndata: {json.dumps({'stage': 'analyzing', 'message': 'Querying live Salon360 analytics...'})}\n\n"
            result = await OwnerAssistantService.handle_chat(db=db, user=user, req=data)
            text = result.reply_text or ""
            # Stream in smooth chunks after grounding verification completes
            chunk_size = 24
            for idx in range(0, len(text), chunk_size):
                piece = text[idx : idx + chunk_size]
                yield f"event: chunk\ndata: {json.dumps({'delta': piece})}\n\n"
                await asyncio.sleep(0.01)
            yield f"event: done\ndata: {json.dumps(result.model_dump(mode='json'))}\n\n"
        except Exception as exc:
            err_msg = str(exc)[:220]
            yield f"event: error\ndata: {json.dumps({'message': err_msg})}\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@ai_router.get(
    "/ai/assistant/sessions",
    response_model=List[OwnerAssistantSessionResponse],
)
async def list_owner_assistant_sessions(
    limit: int = Query(20, ge=1, le=100),
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists previous AI Business Assistant sessions belonging to the authenticated user."""
    res = await db.execute(
        select(OwnerAssistantSession)
        .where(
            OwnerAssistantSession.organization_id == user.organization_id,
            OwnerAssistantSession.user_id == user.id,
        )
        .order_by(desc(OwnerAssistantSession.last_active_at))
        .limit(limit)
    )
    return [OwnerAssistantSessionResponse.model_validate(r) for r in res.scalars().all()]


@ai_router.get(
    "/ai/assistant/sessions/{session_id}",
    response_model=OwnerAssistantSessionResponse,
)
async def get_owner_assistant_session(
    session_id: uuid.UUID,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves a specific AI Business Assistant conversation owned by the caller."""
    row = (
        await db.execute(
            select(OwnerAssistantSession).where(
                OwnerAssistantSession.id == session_id,
                OwnerAssistantSession.organization_id == user.organization_id,
                OwnerAssistantSession.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError(f"Assistant session '{session_id}' not found.")
    return OwnerAssistantSessionResponse.model_validate(row)


@ai_router.delete("/ai/assistant/sessions/{session_id}")
async def delete_owner_assistant_session(
    session_id: uuid.UUID,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Deletes a specific AI Business Assistant conversation owned by the caller."""
    row = (
        await db.execute(
            select(OwnerAssistantSession).where(
                OwnerAssistantSession.id == session_id,
                OwnerAssistantSession.organization_id == user.organization_id,
                OwnerAssistantSession.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError(f"Assistant session '{session_id}' not found.")
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "session_id": str(session_id)}


@ai_router.post(
    "/ai/assistant/actions/{confirmation_id}/confirm",
    response_model=OwnerAssistantPendingSummary,
)
async def confirm_owner_assistant_action(
    confirmation_id: uuid.UUID,
    data: Optional[OwnerActionConfirmRequest] = None,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Explicitly confirms and creates a validated campaign/offer from a pending AI draft."""
    pending, _ = await execute_confirmed_campaign_action(
        db=db,
        organization_id=user.organization_id,
        user=user,
        confirmation_id=confirmation_id,
        submit_for_approval=data.submit_for_approval if data else True,
    )
    db.add(
        AIActionLog(
            id=generate_uuid(),
            organization_id=user.organization_id,
            branch_id=pending.branch_id,
            conversation_id=None,
            actor_kind="owner_assistant",
            tool_name="confirm_campaign_offer_ui",
            arguments={"confirmation_id": str(confirmation_id)},
            result_summary=pending.result_snapshot,
            status="ok",
            latency_ms=0,
            llm_model="explicit-user-confirm",
            prompt_version="owner_assistant_v1.0.0",
        )
    )
    await db.commit()
    return OwnerAssistantPendingSummary.model_validate(pending)


@ai_router.post(
    "/ai/assistant/actions/{confirmation_id}/cancel",
    response_model=OwnerAssistantPendingSummary,
)
async def cancel_owner_assistant_action(
    confirmation_id: uuid.UUID,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Cancels a pending AI campaign/offer draft without creating any database campaign."""
    pending = (
        await db.execute(
            select(OwnerAssistantPendingAction).where(
                OwnerAssistantPendingAction.id == confirmation_id,
                OwnerAssistantPendingAction.organization_id == user.organization_id,
                OwnerAssistantPendingAction.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not pending:
        raise NotFoundError(f"Pending action '{confirmation_id}' not found.")
    if pending.status == "pending":
        pending.status = "cancelled"
        pending.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(pending)
    return OwnerAssistantPendingSummary.model_validate(pending)


@ai_router.get(
    "/ai/assistant/briefing-schedule",
    response_model=List[BriefingScheduleResponse],
)
async def list_briefing_schedules(
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists Morning & Evening executive briefing schedules configured by the caller."""
    res = await db.execute(
        select(ExecutiveBriefingSchedule).where(
            ExecutiveBriefingSchedule.organization_id == user.organization_id,
            ExecutiveBriefingSchedule.user_id == user.id,
        )
    )
    return [BriefingScheduleResponse.model_validate(r) for r in res.scalars().all()]


@ai_router.put(
    "/ai/assistant/briefing-schedule",
    response_model=BriefingScheduleResponse,
)
async def upsert_briefing_schedule(
    data: BriefingScheduleUpsertRequest,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Configures automated Morning/Evening executive summary times and delivery channel."""
    return await OwnerAssistantService.upsert_briefing_schedule(db=db, user=user, req=data)


@ai_router.get(
    "/ai/assistant/briefings",
    response_model=List[BriefingRunResponse],
)
async def list_briefing_runs(
    limit: int = Query(20, ge=1, le=100),
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists generated Morning & Evening executive briefings for the caller."""
    res = await db.execute(
        select(ExecutiveBriefingRun)
        .where(
            ExecutiveBriefingRun.organization_id == user.organization_id,
            ExecutiveBriefingRun.user_id == user.id,
        )
        .order_by(desc(ExecutiveBriefingRun.created_at))
        .limit(limit)
    )
    return [BriefingRunResponse.model_validate(r) for r in res.scalars().all()]


@ai_router.post(
    "/ai/assistant/briefings/generate",
    response_model=BriefingRunResponse,
)
async def generate_executive_briefing_now(
    data: BriefingGenerateRequest,
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Generates a grounded Morning or Evening executive brief on demand (idempotent per day)."""
    run, _ = await OwnerAssistantService.generate_briefing_for_user(
        db=db,
        user=user,
        briefing_type=data.briefing_type,
        branch_id=data.branch_id,
        brief_date=data.brief_date,
    )
    return run


@ai_router.post(
    "/ai/assistant/briefings/process-due",
    response_model=ProcessBriefingsResponse,
)
async def process_due_executive_briefings(
    as_of: Optional[datetime] = Query(None, description="Optional UTC timestamp override for scheduler verification"),
    user: UserSummary = Depends(require_owner_assistant_user),
    db: AsyncSession = Depends(get_db),
):
    """Processes due Morning/Evening executive briefing schedules across the organization."""
    return await OwnerAssistantService.process_due_briefings(
        db=db,
        organization_id=user.organization_id,
        actor_user=user,
        as_of=as_of,
    )
