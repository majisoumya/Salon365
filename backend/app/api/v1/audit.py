"""Audit Logging API Endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.rbac import AuditLogRead
from app.services.rbac_service import RbacService

router = APIRouter(prefix="/audit", tags=["Audit Logs"])


@router.get(
    "/logs",
    response_model=List[AuditLogRead],
    summary="List audit logs",
    dependencies=[Depends(require_permission("audit.read"))],
)
async def list_audit_logs(
    entity_type: Optional[str] = Query(None, description="Filter by entity type (role, user, etc.)"),
    limit: int = Query(50, ge=1, le=200, description="Max entries to return"),
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves immutable audit trail entries for the organization."""
    from app.core.cache import cached_fetch

    async def _load() -> List[AuditLogRead]:
        logs = await RbacService.get_audit_logs(
            db=db,
            organization_id=current_user.organization_id,
            entity_type=entity_type,
            limit=limit,
        )
        return [AuditLogRead.model_validate(l) for l in logs]

    return await cached_fetch(
        db, f"rbac:audit:{current_user.organization_id}:{entity_type}:{limit}", 20.0, _load
    )
