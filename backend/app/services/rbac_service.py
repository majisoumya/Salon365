"""RBAC Service: Role, Permission, and User Management with Auditing."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, joinedload

from app.core.cache import cached_fetch, commit_and_invalidate
from app.core.errors import AppException
from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.identity import Permission, Role, RolePermission, User, UserBranchRole
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.rbac import (
    PermissionRead,
    RoleRead,
    UserBranchRoleRead,
    UserCreateRequest,
    UserRead,
)


class RbacService:
    """Business logic for roles, permissions, user role assignments, and audit logs."""

    @staticmethod
    async def list_permissions(db: AsyncSession) -> List[Permission]:
        """Fetches all system permissions ordered by module and code."""
        stmt = select(Permission).order_by(Permission.module.asc(), Permission.code.asc())
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def list_roles(db: AsyncSession, organization_id: uuid.UUID) -> List[Role]:
        """Fetches all roles (system + org-specific) along with their assigned permissions."""
        stmt = (
            select(Role)
            .where((Role.organization_id.is_(None)) | (Role.organization_id == organization_id))
            .options(selectinload(Role.permissions))
            .order_by(Role.is_system.desc(), Role.name.asc())
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_role(db: AsyncSession, role_id: uuid.UUID, organization_id: uuid.UUID) -> Role:
        """Fetches a specific role by ID."""
        stmt = (
            select(Role)
            .where(
                Role.id == role_id,
                (Role.organization_id.is_(None)) | (Role.organization_id == organization_id),
            )
            .options(selectinload(Role.permissions))
        )
        result = await db.execute(stmt)
        role = result.scalar_one_or_none()
        if not role:
            raise AppException(
                code="ROLE_NOT_FOUND",
                message=f"Role with ID '{role_id}' not found.",
                status_code=404,
            )
        return role

    @staticmethod
    async def update_role_permissions(
        db: AsyncSession,
        role_id: uuid.UUID,
        organization_id: uuid.UUID,
        new_permission_codes: List[str],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Role:
        """
        Updates the permissions assigned to a role.
        - Owner role permissions are system-locked and cannot be stripped.
        - Audits before and after state to audit_logs.
        """
        role = await RbacService.get_role(db, role_id, organization_id)

        if role.name == "owner":
            raise AppException(
                code="PROTECTED_ROLE",
                message="Owner role permissions are system-locked and cannot be modified.",
                status_code=400,
            )

        before_permissions = sorted([p.code for p in role.permissions])

        # Fetch requested permission objects
        perm_stmt = select(Permission).where(Permission.code.in_(new_permission_codes))
        perm_res = await db.execute(perm_stmt)
        new_permissions = list(perm_res.scalars().all())

        # Clear existing role_permissions for this role
        await db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))

        # Assign new permissions
        for p in new_permissions:
            db.add(RolePermission(role_id=role_id, permission_id=p.id))

        after_permissions = sorted([p.code for p in new_permissions])

        # Record audit log
        audit = AuditLog(
            organization_id=organization_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="role.permissions_updated",
            entity_type="role",
            entity_id=str(role_id),
            before_state={"permissions": before_permissions},
            after_state={"permissions": after_permissions},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "rbac:", "auth:")

        # Reload role with updated permissions
        return await RbacService.get_role(db, role_id, organization_id)

    @staticmethod
    async def list_users(db: AsyncSession, organization_id: uuid.UUID) -> List[UserRead]:
        """Lists all staff users in the organization with their assigned branch roles."""
        cache_key = f"rbac:users:{organization_id}"

        async def _load() -> List[UserRead]:
            stmt = (
                select(User)
                .where(User.organization_id == organization_id, User.deleted_at.is_(None))
                .options(
                    selectinload(User.branch_roles)
                    .joinedload(UserBranchRole.role)
                )
                .order_by(User.full_name.asc())
            )
            result = await db.execute(stmt)
            users = result.scalars().all()

            branch_stmt = select(Branch).where(Branch.organization_id == organization_id)
            branch_res = await db.execute(branch_stmt)
            branches_map = {b.id: b.name for b in branch_res.scalars().all()}

            user_reads = []
            for u in users:
                roles_read = []
                for ubr in u.branch_roles:
                    roles_read.append(
                        UserBranchRoleRead(
                            id=ubr.id,
                            role_name=ubr.role.name if ubr.role else "unknown",
                            branch_id=ubr.branch_id,
                            branch_name=branches_map.get(ubr.branch_id) if ubr.branch_id else "All Branches",
                            created_at=ubr.created_at,
                        )
                    )
                user_reads.append(
                    UserRead(
                        id=u.id,
                        email=u.email,
                        phone=u.phone,
                        full_name=u.full_name,
                        is_active=u.is_active,
                        last_login_at=u.last_login_at,
                        roles=roles_read,
                    )
                )
            return user_reads

        return await cached_fetch(db, cache_key, 45.0, _load)

    @staticmethod
    async def create_staff_user(
        db: AsyncSession,
        organization_id: uuid.UUID,
        request: UserCreateRequest,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> User:
        """Creates a new staff user with an initial branch or org-wide role."""
        # 1. Check duplicate email in organization
        existing_stmt = select(User).where(
            User.organization_id == organization_id,
            func.lower(User.email) == request.email.lower().strip(),
            User.deleted_at.is_(None),
        )
        existing = (await db.execute(existing_stmt)).scalar_one_or_none()
        if existing:
            raise AppException(
                code="USER_ALREADY_EXISTS",
                message=f"A user with email '{request.email}' already exists in this organization.",
                status_code=409,
            )

        # 2. Check role exists
        role_stmt = select(Role).where(
            Role.name == request.role_name.lower().strip(),
            (Role.organization_id.is_(None)) | (Role.organization_id == organization_id),
        )
        role = (await db.execute(role_stmt)).scalar_one_or_none()
        if not role:
            raise AppException(
                code="ROLE_NOT_FOUND",
                message=f"Role '{request.role_name}' does not exist.",
                status_code=404,
            )

        # 3. Check branch if specified
        if request.branch_id:
            branch_stmt = select(Branch).where(
                Branch.id == request.branch_id,
                Branch.organization_id == organization_id,
            )
            branch = (await db.execute(branch_stmt)).scalar_one_or_none()
            if not branch:
                raise AppException(
                    code="BRANCH_NOT_FOUND",
                    message="Specified branch does not exist in this organization.",
                    status_code=404,
                )

        # 4. Hash password and insert User
        pwd_hash = hash_password(request.password)
        new_user = User(
            organization_id=organization_id,
            email=request.email.lower().strip(),
            phone=request.phone,
            password_hash=pwd_hash,
            full_name=request.full_name.strip(),
            is_active=True,
        )
        db.add(new_user)
        await db.flush()  # Populates new_user.id

        # 5. Create branch role assignment
        ubr = UserBranchRole(
            user_id=new_user.id,
            role_id=role.id,
            branch_id=request.branch_id,
        )
        db.add(ubr)

        # 6. Audit log
        audit = AuditLog(
            organization_id=organization_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="user.created",
            entity_type="user",
            entity_id=str(new_user.id),
            after_state={
                "email": new_user.email,
                "full_name": new_user.full_name,
                "role": role.name,
                "branch_id": str(request.branch_id) if request.branch_id else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "rbac:", "auth:")
        return new_user

    @staticmethod
    async def assign_user_branch_role(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        role_name: str,
        branch_id: Optional[uuid.UUID],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> UserBranchRole:
        """Assigns a role to a user scoped to a branch (or org-wide if branch_id is None)."""
        # 1. Verify user exists in organization
        user_stmt = select(User).where(
            User.id == user_id,
            User.organization_id == organization_id,
            User.deleted_at.is_(None),
        )
        user = (await db.execute(user_stmt)).scalar_one_or_none()
        if not user:
            raise AppException(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        # 2. Verify role exists
        role_stmt = select(Role).where(
            Role.name == role_name.lower().strip(),
            (Role.organization_id.is_(None)) | (Role.organization_id == organization_id),
        )
        role = (await db.execute(role_stmt)).scalar_one_or_none()
        if not role:
            raise AppException(code="ROLE_NOT_FOUND", message=f"Role '{role_name}' not found.", status_code=404)

        # 3. Verify branch if specified
        if branch_id:
            branch_stmt = select(Branch).where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
            )
            branch = (await db.execute(branch_stmt)).scalar_one_or_none()
            if not branch:
                raise AppException(code="BRANCH_NOT_FOUND", message="Branch not found.", status_code=404)

        # 4. Check for duplicate assignment
        existing_stmt = select(UserBranchRole).where(
            UserBranchRole.user_id == user_id,
            UserBranchRole.role_id == role.id,
            UserBranchRole.branch_id == branch_id,
        )
        existing = (await db.execute(existing_stmt)).scalar_one_or_none()
        if existing:
            raise AppException(
                code="ROLE_ALREADY_ASSIGNED",
                message="User already holds this role for the specified scope.",
                status_code=409,
            )

        ubr = UserBranchRole(
            user_id=user_id,
            role_id=role.id,
            branch_id=branch_id,
        )
        db.add(ubr)

        # Audit
        audit = AuditLog(
            organization_id=organization_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="user.role_assigned",
            entity_type="user",
            entity_id=str(user_id),
            after_state={
                "role": role.name,
                "branch_id": str(branch_id) if branch_id else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "rbac:", "auth:")
        return ubr

    @staticmethod
    async def remove_user_branch_role(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        assignment_id: uuid.UUID,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Removes a role assignment from a user."""
        stmt = (
            select(UserBranchRole)
            .join(User, User.id == UserBranchRole.user_id)
            .where(
                UserBranchRole.id == assignment_id,
                UserBranchRole.user_id == user_id,
                User.organization_id == organization_id,
            )
            .options(joinedload(UserBranchRole.role))
        )
        ubr = (await db.execute(stmt)).scalar_one_or_none()
        if not ubr:
            raise AppException(
                code="ASSIGNMENT_NOT_FOUND",
                message="Role assignment not found for this user.",
                status_code=404,
            )

        # Safety check: Cannot remove the last owner assignment
        if ubr.role and ubr.role.name == "owner":
            owner_count_stmt = (
                select(func.count(UserBranchRole.id))
                .join(Role, Role.id == UserBranchRole.role_id)
                .join(User, User.id == UserBranchRole.user_id)
                .where(
                    Role.name == "owner",
                    User.organization_id == organization_id,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
            count = (await db.execute(owner_count_stmt)).scalar() or 0
            if count <= 1:
                raise AppException(
                    code="SOLE_OWNER_PROTECTION",
                    message="Cannot remove the organization's sole active owner account.",
                    status_code=400,
                )

        role_name = ubr.role.name if ubr.role else "unknown"
        branch_id = ubr.branch_id

        await db.delete(ubr)

        audit = AuditLog(
            organization_id=organization_id,
            actor_type="user",
            actor_id=str(actor_user.id),
            action="user.role_removed",
            entity_type="user",
            entity_id=str(user_id),
            before_state={
                "assignment_id": str(assignment_id),
                "role": role_name,
                "branch_id": str(branch_id) if branch_id else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)

        await commit_and_invalidate(db, "rbac:", "auth:")

    @staticmethod
    async def get_audit_logs(
        db: AsyncSession,
        organization_id: uuid.UUID,
        entity_type: Optional[str] = None,
        limit: int = 50,
    ) -> List[AuditLog]:
        """Fetches audit logs for the organization."""
        query = select(AuditLog).where(AuditLog.organization_id == organization_id)
        if entity_type:
            query = query.where(AuditLog.entity_type == entity_type)
        query = query.order_by(AuditLog.created_at.desc()).limit(min(limit, 200))

        result = await db.execute(query)
        return list(result.scalars().all())
