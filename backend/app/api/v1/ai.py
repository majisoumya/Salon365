"""AI Receptionist Turn, Tool Audit Logs, Knowledge Articles & Human Takeover Endpoints."""

from datetime import datetime, timedelta, timezone
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.errors import NotFoundError
from app.db.base import generate_uuid
from app.db.session import get_db
from app.models.ai import AIActionLog, AIPendingAction, KnowledgeArticle
from app.models.tenancy import Branch
from app.schemas.ai import (
    AIActionLogResponse,
    AIPendingActionResponse,
    AIReceptionistTurnRequest,
    AIReceptionistTurnResponse,
    KnowledgeArticleCreate,
    KnowledgeArticleResponse,
)
from app.schemas.auth import UserSummary
from app.schemas.whatsapp import WhatsAppConversationResponse
from app.services.ai.receptionist_graph import ReceptionistService

ai_router = APIRouter(tags=["AI Receptionist & Grounding"])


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
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists recent AI tool invocations, validation statuses, latencies, and token counts."""
    stmt = select(AIActionLog).where(AIActionLog.organization_id == user.organization_id)
    if branch_id:
        stmt = stmt.where(AIActionLog.branch_id == branch_id)
    if conversation_id:
        stmt = stmt.where(AIActionLog.conversation_id == conversation_id)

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
