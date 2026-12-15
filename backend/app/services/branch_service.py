"""Branch Management Service: Physical Locations, Hours, Closures, and Settings Cloning."""

import re
import uuid
from datetime import datetime, time
from typing import List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import commit_and_invalidate
from app.core.errors import AppException
from app.models.audit import AuditLog
from app.models.settings import BusinessSetting
from app.models.tenancy import Branch, BranchClosure, BranchHours
from app.schemas.auth import UserSummary
from app.schemas.tenancy import (
    BranchClosureCreate,
    BranchCreate,
    BranchHoursItem,
    BranchUpdate,
)


def _parse_time(time_str: str) -> time:
    """Parses HH:MM or HH:MM:SS string to datetime.time."""
    parts = time_str.split(":")
    return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 else 0)


def _format_time(t: time) -> str:
    """Formats datetime.time to HH:MM:SS."""
    return t.strftime("%H:%M:%S")


class BranchService:
    """Encapsulates salon branch operations, opening hours, holiday closures, and configuration."""

    @staticmethod
    async def list_branches(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: UserSummary,
    ) -> List[Branch]:
        """
        Lists branches accessible to the authenticated staff member.
        - Owners and staff with org-wide roles see all active branches.
        - Branch-scoped staff see only branches they are assigned to.
        """
        query = (
            select(Branch)
            .where(Branch.organization_id == organization_id, Branch.deleted_at.is_(None))
            .options(
                selectinload(Branch.hours),
                selectinload(Branch.closures),
            )
            .order_by(Branch.name.asc())
        )

        is_owner = "*" in user.permissions or any(r.role == "owner" for r in user.roles)
        has_org_scope = any(r.branch_id is None for r in user.roles)

        if not is_owner and not has_org_scope:
            allowed_branch_ids = [r.branch_id for r in user.roles if r.branch_id is not None]
            query = query.where(Branch.id.in_(allowed_branch_ids))

        result = await db.execute(query)
        return list(result.scalars().all())

    @staticmethod
    async def get_branch(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> Branch:
        """Fetches a single branch with operating hours and scheduled closures."""
        stmt = (
            select(Branch)
            .where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
            .options(
                selectinload(Branch.hours),
                selectinload(Branch.closures),
            )
        )
        result = await db.execute(stmt)
        branch = result.scalar_one_or_none()
        if not branch:
            raise AppException(
                code="BRANCH_NOT_FOUND",
                message=f"Branch with ID '{branch_id}' not found.",
                status_code=404,
            )
        return branch

    @staticmethod
    async def create_branch(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: BranchCreate,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Branch:
        """
        Creates a new branch for the organization and seeds initial default 7-day operating hours.
        """
        clean_code = data.code.strip().upper()

        # Check unique code within organization
        code_stmt = select(Branch).where(
            Branch.organization_id == organization_id,
            Branch.code == clean_code,
            Branch.deleted_at.is_(None),
        )
        if (await db.execute(code_stmt)).scalar_one_or_none():
            raise AppException(
                code="BRANCH_CODE_EXISTS",
                message=f"Branch code '{clean_code}' is already in use in this organization.",
                status_code=409,
            )

        # Generate slug
        if data.public_slug:
            slug = re.sub(r"[^a-z0-9-]", "", data.public_slug.lower().strip().replace(" ", "-"))
        else:
            base_slug = re.sub(r"[^a-z0-9-]", "", data.name.lower().strip().replace(" ", "-"))
            slug = f"{base_slug}-{str(uuid.uuid4())[:6]}"

        # Check unique slug
        slug_stmt = select(Branch).where(Branch.public_slug == slug)
        if (await db.execute(slug_stmt)).scalar_one_or_none():
            slug = f"{slug}-{str(uuid.uuid4())[:4]}"

        source_branch = None
        if data.clone_from_branch_id:
            source_branch = await BranchService.get_branch(
                db, data.clone_from_branch_id, organization_id
            )

        new_branch = Branch(
            organization_id=organization_id,
            name=data.name.strip(),
            code=clean_code,
            address=data.address.strip(),
            city=data.city.strip(),
            phone=data.phone.strip(),
            whatsapp_phone_number_id=data.whatsapp_phone_number_id,
            timezone=data.timezone,
            is_active=True,
            public_slug=slug,
        )
        db.add(new_branch)
        await db.flush()

        if source_branch:
            if source_branch.hours:
                for h in source_branch.hours:
                    db.add(
                        BranchHours(
                            branch_id=new_branch.id,
                            weekday=h.weekday,
                            open_time=h.open_time,
                            close_time=h.close_time,
                            is_closed=h.is_closed,
                        )
                    )
            else:
                for weekday in range(7):
                    is_sunday = weekday == 6
                    db.add(
                        BranchHours(
                            branch_id=new_branch.id,
                            weekday=weekday,
                            open_time=time(10, 0) if is_sunday else time(9, 0),
                            close_time=time(19, 0) if is_sunday else time(20, 0),
                            is_closed=False,
                        )
                    )

            source_settings_stmt = select(BusinessSetting).where(
                BusinessSetting.organization_id == organization_id,
                BusinessSetting.branch_id == source_branch.id,
            )
            source_settings = (await db.execute(source_settings_stmt)).scalars().all()
            for s in source_settings:
                db.add(
                    BusinessSetting(
                        organization_id=organization_id,
                        branch_id=new_branch.id,
                        key=s.key,
                        value=s.value,
                        updated_by_user_id=actor_user.id,
                    )
                )
        else:
            # Seed standard 7-day operating hours
            # Mon-Sat: 09:00 - 20:00, Sun: 10:00 - 19:00
            for weekday in range(7):
                is_sunday = weekday == 6
                hours_row = BranchHours(
                    branch_id=new_branch.id,
                    weekday=weekday,
                    open_time=time(10, 0) if is_sunday else time(9, 0),
                    close_time=time(19, 0) if is_sunday else time(20, 0),
                    is_closed=False,
                )
                db.add(hours_row)

        # Audit
        audit = AuditLog(
            organization_id=organization_id,
            branch_id=new_branch.id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.created",
            entity_type="branch",
            entity_id=str(new_branch.id),
            after_state={
                "name": new_branch.name,
                "code": new_branch.code,
                "city": new_branch.city,
                "timezone": new_branch.timezone,
                **({"cloned_from_branch_id": str(source_branch.id)} if source_branch else {}),
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")
        return await BranchService.get_branch(db, new_branch.id, organization_id)

    @staticmethod
    async def update_branch(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        data: BranchUpdate,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Branch:
        """Updates branch metadata (name, address, contact, timezone, active status)."""
        branch = await BranchService.get_branch(db, branch_id, organization_id)

        before_state = {
            "name": branch.name,
            "address": branch.address,
            "city": branch.city,
            "phone": branch.phone,
            "timezone": branch.timezone,
            "is_active": branch.is_active,
        }

        if data.name is not None:
            branch.name = data.name.strip()
        if data.address is not None:
            branch.address = data.address.strip()
        if data.city is not None:
            branch.city = data.city.strip()
        if data.phone is not None:
            branch.phone = data.phone.strip()
        if data.whatsapp_phone_number_id is not None:
            branch.whatsapp_phone_number_id = data.whatsapp_phone_number_id.strip() if data.whatsapp_phone_number_id else None
        if data.timezone is not None:
            branch.timezone = data.timezone
        if data.is_active is not None:
            branch.is_active = data.is_active

        after_state = {
            "name": branch.name,
            "address": branch.address,
            "city": branch.city,
            "phone": branch.phone,
            "timezone": branch.timezone,
            "is_active": branch.is_active,
        }

        audit = AuditLog(
            organization_id=organization_id,
            branch_id=branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.updated",
            entity_type="branch",
            entity_id=str(branch_id),
            before_state=before_state,
            after_state=after_state,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")
        return await BranchService.get_branch(db, branch_id, organization_id)

    @staticmethod
    async def delete_branch(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Soft-deletes/archives a branch (preventing deletion of the last remaining branch)."""
        from datetime import datetime, timezone
        from sqlalchemy import func

        branch = await BranchService.get_branch(db, branch_id, organization_id)

        remaining_stmt = select(func.count(Branch.id)).where(
            Branch.organization_id == organization_id,
            Branch.deleted_at.is_(None),
        )
        remaining_count = int((await db.execute(remaining_stmt)).scalar_one() or 0)
        if remaining_count <= 1:
            raise AppException(
                code="CANNOT_DELETE_LAST_BRANCH",
                message="Cannot delete the last remaining branch of the organization.",
                status_code=400,
            )

        before_state = {
            "name": branch.name,
            "code": branch.code,
            "is_active": branch.is_active,
        }
        suffix = f"-del-{str(branch.id)[:6]}"
        branch.deleted_at = datetime.now(timezone.utc)
        branch.is_active = False
        branch.code = f"{branch.code[:40]}{suffix}"
        branch.public_slug = f"{branch.public_slug[:88]}{suffix}"

        audit = AuditLog(
            organization_id=organization_id,
            branch_id=branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.deleted",
            entity_type="branch",
            entity_id=str(branch_id),
            before_state=before_state,
            after_state={"deleted_at": branch.deleted_at.isoformat(), "is_active": False},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)
        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")

    @staticmethod
    async def set_branch_hours(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        hours_items: List[BranchHoursItem],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> List[BranchHours]:
        """Replaces weekly operating hours for all 7 weekdays."""
        branch = await BranchService.get_branch(db, branch_id, organization_id)

        # Validate that all 7 weekdays are provided
        weekdays_provided = set(h.weekday for h in hours_items)
        if weekdays_provided != set(range(7)):
            raise AppException(
                code="INVALID_HOURS",
                message="Operating hours must be specified for all 7 weekdays (0 through 6).",
                status_code=400,
            )

        # Validate close_time > open_time if not closed
        for h in hours_items:
            ot = _parse_time(h.open_time)
            ct = _parse_time(h.close_time)
            if not h.is_closed and ct <= ot:
                raise AppException(
                    code="INVALID_HOURS",
                    message=f"Weekday {h.weekday}: closing time ({h.close_time}) must be after opening time ({h.open_time}).",
                    status_code=400,
                )

        # Clear existing hours
        await db.execute(delete(BranchHours).where(BranchHours.branch_id == branch_id))

        # Insert new hours
        new_hours_records = []
        for h in hours_items:
            row = BranchHours(
                branch_id=branch_id,
                weekday=h.weekday,
                open_time=_parse_time(h.open_time),
                close_time=_parse_time(h.close_time),
                is_closed=h.is_closed,
            )
            db.add(row)
            new_hours_records.append(row)

        audit = AuditLog(
            organization_id=organization_id,
            branch_id=branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.hours_updated",
            entity_type="branch_hours",
            entity_id=str(branch_id),
            after_state={"hours": [h.model_dump() for h in hours_items]},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")
        return new_hours_records

    @staticmethod
    async def add_branch_closure(
        db: AsyncSession,
        branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        data: BranchClosureCreate,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> BranchClosure:
        """Adds a scheduled holiday or operating closure."""
        await BranchService.get_branch(db, branch_id, organization_id)

        closure = BranchClosure(
            branch_id=branch_id,
            start_date=data.start_date,
            end_date=data.end_date,
            reason=data.reason.strip(),
            override_open_time=_parse_time(data.override_open_time) if data.override_open_time else None,
            override_close_time=_parse_time(data.override_close_time) if data.override_close_time else None,
        )
        db.add(closure)

        audit = AuditLog(
            organization_id=organization_id,
            branch_id=branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.closure_added",
            entity_type="branch_closure",
            entity_id=str(branch_id),
            after_state={
                "start_date": str(data.start_date),
                "end_date": str(data.end_date),
                "reason": data.reason,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")
        return closure

    @staticmethod
    async def delete_branch_closure(
        db: AsyncSession,
        branch_id: uuid.UUID,
        closure_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Removes a scheduled holiday or operating closure."""
        await BranchService.get_branch(db, branch_id, organization_id)

        stmt = select(BranchClosure).where(
            BranchClosure.id == closure_id,
            BranchClosure.branch_id == branch_id,
        )
        closure = (await db.execute(stmt)).scalar_one_or_none()
        if not closure:
            raise AppException(
                code="CLOSURE_NOT_FOUND",
                message=f"Closure with ID '{closure_id}' not found.",
                status_code=404,
            )

        reason = closure.reason
        await db.delete(closure)

        audit = AuditLog(
            organization_id=organization_id,
            branch_id=branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.closure_deleted",
            entity_type="branch_closure",
            entity_id=str(closure_id),
            before_state={"reason": reason},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")

    @staticmethod
    async def clone_branch_settings(
        db: AsyncSession,
        target_branch_id: uuid.UUID,
        source_branch_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Copies operating hours and branch-level business settings from source branch to target branch."""
        if target_branch_id == source_branch_id:
            raise AppException(
                code="INVALID_CLONE",
                message="Cannot clone settings from a branch to itself.",
                status_code=400,
            )

        source_branch = await BranchService.get_branch(db, source_branch_id, organization_id)
        target_branch = await BranchService.get_branch(db, target_branch_id, organization_id)

        # 1. Copy Operating Hours
        await db.execute(delete(BranchHours).where(BranchHours.branch_id == target_branch_id))
        for h in source_branch.hours:
            db.add(
                BranchHours(
                    branch_id=target_branch_id,
                    weekday=h.weekday,
                    open_time=h.open_time,
                    close_time=h.close_time,
                    is_closed=h.is_closed,
                )
            )

        # 2. Copy Business Settings
        source_settings_stmt = select(BusinessSetting).where(
            BusinessSetting.organization_id == organization_id,
            BusinessSetting.branch_id == source_branch_id,
        )
        source_settings = (await db.execute(source_settings_stmt)).scalars().all()

        await db.execute(
            delete(BusinessSetting).where(
                BusinessSetting.organization_id == organization_id,
                BusinessSetting.branch_id == target_branch_id,
            )
        )
        for s in source_settings:
            db.add(
                BusinessSetting(
                    organization_id=organization_id,
                    branch_id=target_branch_id,
                    key=s.key,
                    value=s.value,
                    updated_by_user_id=actor_user.id,
                )
            )

        audit = AuditLog(
            organization_id=organization_id,
            branch_id=target_branch_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="branch.settings_cloned",
            entity_type="branch",
            entity_id=str(target_branch_id),
            after_state={"source_branch_id": str(source_branch_id)},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "public:", "dashboard:", "settings:", "availability:", "branch:")
