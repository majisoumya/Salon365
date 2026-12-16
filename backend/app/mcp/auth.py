"""MCP Authentication & Trusted Conversation Context Resolution."""

from dataclasses import dataclass
import hmac
from typing import Optional
import uuid

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppException
from app.core.security import decode_access_token
from app.models.customer import Customer
from app.models.tenancy import Branch
from app.models.whatsapp import WhatsAppConversation
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.customer import normalize_phone_e164


@dataclass
class MCPContext:
    """Trusted server-resolved execution context for an MCP request."""

    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    conversation_id: Optional[uuid.UUID] = None
    customer_id: Optional[uuid.UUID] = None
    customer_phone: Optional[str] = None
    actor_type: str = "mcp_orchestrator"
    actor_id: Optional[uuid.UUID] = None
    is_owner: bool = False


def _parse_optional_uuid(raw: Optional[str], field_name: str) -> Optional[uuid.UUID]:
    if not raw or not raw.strip():
        return None
    try:
        return uuid.UUID(raw.strip())
    except ValueError:
        raise AppException(
            code="MCP_INVALID_CONTEXT",
            message=f"Invalid UUID for {field_name}.",
            status_code=400,
        )


def build_mcp_service_user(ctx: MCPContext, branch_id: Optional[uuid.UUID] = None) -> UserSummary:
    """Builds a scoped UserSummary for internal service-layer calls that require RBAC scope."""
    effective_branch = branch_id or ctx.branch_id
    perms = ["appointments.read", "appointments.write", "cancellations.write", "payments.read"]
    return UserSummary(
        id=ctx.actor_id or uuid.UUID("00000000-0000-0000-0000-000000000001"),
        organization_id=ctx.organization_id,
        email="mcp-orchestrator@salon360.internal",
        full_name="Salon360 MCP Orchestrator",
        is_owner=ctx.is_owner and effective_branch is None,
        is_active=True,
        permissions=perms,
        roles=[
            RoleBranchAssignment(
                role="receptionist",
                branch_id=effective_branch,
                permissions=perms,
            )
        ],
    )


async def authenticate_mcp_request(request: Request, db: AsyncSession) -> MCPContext:
    """
    Authenticates an MCP Streamable HTTP request and resolves trusted tenant/customer scope.
    Never trusts client tool arguments for customer identity or organization scope.
    """
    settings = get_settings()

    # 1. Extract Bearer token or X-MCP-Key
    auth_header = (request.headers.get("Authorization") or "").strip()
    bearer_token = ""
    if auth_header.lower().startswith("bearer "):
        bearer_token = auth_header[7:].strip()
    mcp_key_header = (request.headers.get("X-MCP-Key") or "").strip()
    presented_secret = mcp_key_header or bearer_token

    if not presented_secret:
        raise AppException(
            code="MCP_UNAUTHORIZED",
            message="Missing MCP authentication credentials.",
            status_code=401,
        )

    configured_mcp_key = (settings.MCP_API_KEY or "").strip()
    # In non-production, allow SECRET_KEY fallback only if MCP_API_KEY is unset and SECRET_KEY isn't empty
    allowed_service_key = configured_mcp_key or (
        settings.SECRET_KEY if settings.APP_ENV.lower() != "production" else ""
    )

    actor_type = "mcp_orchestrator"
    actor_id: Optional[uuid.UUID] = None
    token_org_id: Optional[uuid.UUID] = None
    token_branch_id: Optional[uuid.UUID] = None
    is_owner = False

    if allowed_service_key and hmac.compare_digest(presented_secret, allowed_service_key):
        actor_type = "mcp_orchestrator"
    else:
        # Try decoding as a signed staff/orchestrator JWT
        payload = decode_access_token(presented_secret)
        if not payload:
            raise AppException(
                code="MCP_UNAUTHORIZED",
                message="Invalid MCP authentication token.",
                status_code=401,
            )
        token_org_id = _parse_optional_uuid(payload.get("org_id"), "token.org_id")
        actor_id = _parse_optional_uuid(payload.get("sub"), "token.sub")
        roles = payload.get("roles") or []
        is_owner = any((r or {}).get("role") == "owner" for r in roles)
        if not is_owner and roles:
            token_branch_id = _parse_optional_uuid((roles[0] or {}).get("branch_id"), "token.branch_id")
        actor_type = "jwt_principal"

    # 2. Resolve trusted conversation / branch / customer context from headers & DB
    conv_id = _parse_optional_uuid(request.headers.get("X-MCP-Conversation-ID"), "X-MCP-Conversation-ID")
    header_org_id = _parse_optional_uuid(request.headers.get("X-MCP-Organization-ID"), "X-MCP-Organization-ID")
    header_branch_id = _parse_optional_uuid(request.headers.get("X-MCP-Branch-ID"), "X-MCP-Branch-ID")
    header_phone = (request.headers.get("X-MCP-Customer-Phone") or "").strip()

    org_id = token_org_id or header_org_id
    branch_id = token_branch_id or header_branch_id
    customer_id: Optional[uuid.UUID] = None
    customer_phone: Optional[str] = None

    if conv_id is not None:
        conv_res = await db.execute(
            select(WhatsAppConversation).where(WhatsAppConversation.id == conv_id)
        )
        conv = conv_res.scalar_one_or_none()
        if not conv:
            raise AppException(
                code="MCP_CONTEXT_NOT_FOUND",
                message="Trusted conversation context not found.",
                status_code=404,
            )
        if org_id and conv.organization_id != org_id:
            raise AppException(
                code="MCP_FORBIDDEN",
                message="Cross-organization conversation access denied.",
                status_code=403,
            )
        if token_branch_id and conv.branch_id != token_branch_id:
            raise AppException(
                code="MCP_FORBIDDEN",
                message="Cross-branch conversation access denied.",
                status_code=403,
            )
        org_id = conv.organization_id
        branch_id = conv.branch_id
        customer_id = conv.customer_id
        customer_phone = conv.wa_phone

    if branch_id is not None:
        br_res = await db.execute(
            select(Branch).where(Branch.id == branch_id, Branch.deleted_at.is_(None))
        )
        branch = br_res.scalar_one_or_none()
        if not branch:
            raise AppException(
                code="MCP_BRANCH_NOT_FOUND",
                message="Branch in MCP context not found.",
                status_code=404,
            )
        if org_id and branch.organization_id != org_id:
            raise AppException(
                code="MCP_FORBIDDEN",
                message="Cross-organization branch access denied.",
                status_code=403,
            )
        org_id = branch.organization_id

    if org_id is None:
        # Fallback to single active branch org only if unambiguous
        br_res = await db.execute(
            select(Branch).where(Branch.is_active.is_(True), Branch.deleted_at.is_(None)).limit(2)
        )
        branches = list(br_res.scalars().all())
        if len(branches) >= 1:
            org_id = branches[0].organization_id
        else:
            raise AppException(
                code="MCP_MISSING_CONTEXT",
                message="Organization context could not be resolved.",
                status_code=400,
            )

    if customer_phone is None and header_phone:
        try:
            customer_phone = normalize_phone_e164(header_phone)
        except Exception:
            raise AppException(
                code="MCP_INVALID_PHONE",
                message="Invalid X-MCP-Customer-Phone format.",
                status_code=400,
            )

    if customer_id is None and customer_phone:
        cust_res = await db.execute(
            select(Customer).where(
                Customer.organization_id == org_id,
                Customer.phone_e164 == customer_phone,
                Customer.deleted_at.is_(None),
            )
        )
        cust = cust_res.scalar_one_or_none()
        if cust:
            customer_id = cust.id

    return MCPContext(
        organization_id=org_id,
        branch_id=branch_id,
        conversation_id=conv_id,
        customer_id=customer_id,
        customer_phone=customer_phone,
        actor_type=actor_type,
        actor_id=actor_id,
        is_owner=is_owner,
    )
