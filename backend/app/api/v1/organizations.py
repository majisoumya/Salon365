"""Organization Profile and Global Settings API Endpoints."""

import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_owner, require_permission
from app.core.errors import AppException
from app.db.session import get_db
from app.models.audit import AuditLog
from app.models.tenancy import Organization
from app.schemas.auth import UserSummary
from app.schemas.tenancy import BusinessSettingsUpdate, OrganizationRead, OrganizationUpdate
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get(
    "/current",
    response_model=OrganizationRead,
    summary="Get current organization profile",
)
async def get_current_organization(
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetches details and branding for the current tenant organization."""
    stmt = select(Organization).where(Organization.id == current_user.organization_id)
    org = (await db.execute(stmt)).scalar_one_or_none()
    if not org:
        raise AppException(code="ORG_NOT_FOUND", message="Organization not found.", status_code=404)
    return org


@router.patch(
    "/current",
    response_model=OrganizationRead,
    summary="Update organization profile and branding",
    dependencies=[Depends(require_owner)],
)
async def update_current_organization(
    payload: OrganizationUpdate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates organization name, currency, timezone, logo, and brand colors."""
    stmt = select(Organization).where(Organization.id == current_user.organization_id)
    org = (await db.execute(stmt)).scalar_one_or_none()
    if not org:
        raise AppException(code="ORG_NOT_FOUND", message="Organization not found.", status_code=404)

    before_state = {
        "name": org.name,
        "currency": org.currency,
        "timezone": org.timezone,
        "brand_colors": org.brand_colors,
    }

    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.legal_name is not None:
        org.legal_name = payload.legal_name.strip() if payload.legal_name else None
    if payload.currency is not None:
        org.currency = payload.currency.upper().strip()
    if payload.timezone is not None:
        org.timezone = payload.timezone
    if payload.default_language is not None:
        org.default_language = payload.default_language
    if payload.logo_url is not None:
        org.logo_url = payload.logo_url
    if payload.brand_colors is not None:
        org.brand_colors = payload.brand_colors

    after_state = {
        "name": org.name,
        "currency": org.currency,
        "timezone": org.timezone,
        "brand_colors": org.brand_colors,
    }

    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    audit = AuditLog(
        organization_id=org.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="organization.updated",
        entity_type="organization",
        entity_id=str(org.id),
        before_state=before_state,
        after_state=after_state,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(audit)

    await db.commit()
    return org


@router.get(
    "/current/settings",
    response_model=Dict[str, Any],
    summary="Get organization default business settings",
)
async def get_org_settings(
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves organization-level default business policies."""
    settings = await SettingsService.get_effective_settings(
        db=db,
        organization_id=current_user.organization_id,
        branch_id=None,
    )
    return settings


@router.put(
    "/current/settings",
    response_model=Dict[str, Any],
    summary="Update organization default business settings",
    dependencies=[Depends(require_permission("settings.manage"))],
)
async def update_org_settings(
    payload: BusinessSettingsUpdate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates organization-wide business policies."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    updated = await SettingsService.update_settings(
        db=db,
        organization_id=current_user.organization_id,
        branch_id=None,
        settings_dict=payload.settings,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return updated
