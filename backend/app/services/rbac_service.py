"""RBAC Service: Role, Permission, and User Management with Auditing."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, joinedload

from app.core.cache import cached_fetch, commit_and_invalidate
from app.core.errors import AppException
from app.core.permissions import (
    PERMISSION_REGISTRY,
    bump_org_permission_version,
    bump_user_permission_version,
    validate_permission_codes,
)
from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.identity import (
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    UserBranchRole,
    UserPermissionOverride,
)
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
    async def _ensure_registry_permissions(db: AsyncSession) -> None:
        """
        Ensures all 30 central registry permissions exist in the database and that the
        protected system 'owner' role holds all of them without altering custom roles.
        """
        existing_rows = (await db.execute(select(Permission))).scalars().all()
        by_code = {p.code: p for p in existing_rows}
        created_any = False
        for pdef in PERMISSION_REGISTRY:
            if pdef.code not in by_code:
                perm = Permission(
                    code=pdef.code,
                    module=pdef.module,
                    description=pdef.description,
                )
                db.add(perm)
                by_code[pdef.code] = perm
                created_any = True

        if created_any:
            await db.flush()
            owner_roles = (
                await db.execute(
                    select(Role)
                    .where(Role.name == "owner", Role.is_system.is_(True))
                    .options(selectinload(Role.permissions))
                )
            ).scalars().all()
            for owner_role in owner_roles:
                held = {p.code for p in owner_role.permissions}
                for pdef in PERMISSION_REGISTRY:
                    if pdef.code not in held:
                        db.add(RolePermission(role_id=owner_role.id, permission_id=by_code[pdef.code].id))
            await commit_and_invalidate(db, "rbac:")

    @staticmethod
    async def list_permissions(db: AsyncSession) -> List[Permission]:
        """Fetches all system permissions ordered by module and code."""
        await RbacService._ensure_registry_permissions(db)
        stmt = select(Permission).order_by(Permission.module.asc(), Permission.code.asc())
        result = await db.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def list_roles(db: AsyncSession, organization_id: uuid.UUID) -> List[Role]:
        """Fetches all roles (system + org-specific) along with their assigned permissions."""
        await RbacService._ensure_registry_permissions(db)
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

        valid_codes, unknown_codes, restricted_codes = validate_permission_codes(
            new_permission_codes, allow_owner_only=False
        )
        if unknown_codes:
            raise AppException(
                code="UNKNOWN_PERMISSION",
                message=f"Unknown permission key(s): {', '.join(unknown_codes)}",
                status_code=400,
            )
        if restricted_codes:
            raise AppException(
                code="OWNER_ONLY_PERMISSION_RESTRICTED",
                message=f"Owner-only permission(s) cannot be granted to non-owner roles: {', '.join(restricted_codes)}",
                status_code=400,
            )

        before_permissions = sorted([p.code for p in role.permissions])

        # Fetch requested permission objects
        perm_stmt = select(Permission).where(Permission.code.in_(valid_codes)) if valid_codes else None
        new_permissions = list((await db.execute(perm_stmt)).scalars().all()) if perm_stmt is not None else []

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

        await commit_and_invalidate(db, "rbac:", "auth:", "staff:")
        bump_org_permission_version(organization_id)

        # Reload role with updated permissions
        return await RbacService.get_role(db, role_id, organization_id)

    @staticmethod
    async def create_custom_role(
        db: AsyncSession,
        organization_id: uuid.UUID,
        name: str,
        description: Optional[str],
        permission_codes: List[str],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Role:
        """Creates a customizable non-system role scoped to the organization."""
        clean_name = name.strip().lower().replace(" ", "_")
        if clean_name in {"owner", "branch_manager", "receptionist", "stylist"}:
            raise AppException(
                code="RESERVED_ROLE_NAME",
                message=f"'{clean_name}' is a reserved system role name.",
                status_code=400,
            )

        existing = (
            await db.execute(
                select(Role).where(
                    Role.name == clean_name,
                    (Role.organization_id.is_(None)) | (Role.organization_id == organization_id),
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise AppException(
                code="ROLE_ALREADY_EXISTS",
                message=f"Role '{clean_name}' already exists.",
                status_code=409,
            )

        valid_codes, unknown_codes, restricted_codes = validate_permission_codes(
            permission_codes, allow_owner_only=False
        )
        if unknown_codes:
            raise AppException(
                code="UNKNOWN_PERMISSION",
                message=f"Unknown permission key(s): {', '.join(unknown_codes)}",
                status_code=400,
            )
        if restricted_codes:
            raise AppException(
                code="OWNER_ONLY_PERMISSION_RESTRICTED",
                message=f"Owner-only permission(s) cannot be assigned to custom roles: {', '.join(restricted_codes)}",
                status_code=400,
            )

        new_role = Role(
            organization_id=organization_id,
            name=clean_name,
            description=description.strip() if description else None,
            is_system=False,
        )
        db.add(new_role)
        await db.flush()

        if valid_codes:
            perms = (await db.execute(select(Permission).where(Permission.code.in_(valid_codes)))).scalars().all()
            for p in perms:
                db.add(RolePermission(role_id=new_role.id, permission_id=p.id))

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="role.created",
                entity_type="role",
                entity_id=str(new_role.id),
                after_state={"name": clean_name, "permissions": sorted(valid_codes)},
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await commit_and_invalidate(db, "rbac:")
        return await RbacService.get_role(db, new_role.id, organization_id)

    @staticmethod
    async def delete_custom_role(
        db: AsyncSession,
        role_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Deletes a non-system custom role."""
        role = await RbacService.get_role(db, role_id, organization_id)
        if role.is_system or role.organization_id is None:
            raise AppException(
                code="PROTECTED_ROLE",
                message="System roles cannot be deleted.",
                status_code=400,
            )
        await db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
        await db.delete(role)
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="role.deleted",
                entity_type="role",
                entity_id=str(role_id),
                before_state={"name": role.name},
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await commit_and_invalidate(db, "rbac:", "auth:", "staff:")
        bump_org_permission_version(organization_id)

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
        # 0. Enforce role-creation hierarchy:
        #    - Owner creates Branch Manager accounts in Owner Portal.
        #    - Branch Manager creates Receptionist & Stylist accounts for their own branch(es).
        target_role = request.role_name.lower().strip()
        if actor_user.is_owner:
            if target_role != "branch_manager":
                raise AppException(
                    code="ROLE_CREATION_RESTRICTED",
                    message="Owner can only create Branch Manager accounts. Receptionist and Stylist accounts must be created in the Branch Manager Portal.",
                    status_code=403,
                )
        else:
            if target_role not in {"receptionist", "stylist"}:
                raise AppException(
                    code="ROLE_CREATION_RESTRICTED",
                    message="Branch Managers can only create Receptionist and Stylist accounts.",
                    status_code=403,
                )
            has_org_scope = any(r.branch_id is None for r in actor_user.roles)
            accessible_branches = {r.branch_id for r in actor_user.roles if r.branch_id is not None}
            if not request.branch_id or (not has_org_scope and request.branch_id not in accessible_branches):
                raise AppException(
                    code="BRANCH_ACCESS_DENIED",
                    message="Branch Managers can only create Receptionist and Stylist accounts for their assigned branch.",
                    status_code=403,
                )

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

        await commit_and_invalidate(db, "rbac:", "auth:", "staff:")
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

        await commit_and_invalidate(db, "rbac:", "auth:", "staff:")
        bump_user_permission_version(user_id)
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

        await commit_and_invalidate(db, "rbac:", "auth:", "staff:")
        bump_user_permission_version(user_id)

    @staticmethod
    async def update_user_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        is_active: bool,
        reason: Optional[str],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> UserRead:
        """Activates, suspends, or deactivates a staff user account (preventing self-deactivation)."""
        if user_id == actor_user.id and not is_active:
            raise AppException(
                code="SELF_MODIFICATION_FORBIDDEN",
                message="You cannot deactivate or suspend your own account.",
                status_code=400,
            )

        stmt = (
            select(User)
            .where(User.id == user_id, User.organization_id == organization_id, User.deleted_at.is_(None))
            .options(selectinload(User.branch_roles).joinedload(UserBranchRole.role))
        )
        user = (await db.execute(stmt)).scalar_one_or_none()
        if not user:
            raise AppException(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        target_roles = {ubr.role.name for ubr in user.branch_roles if ubr.role}
        if "owner" in target_roles and not actor_user.is_owner:
            raise AppException(
                code="OWNER_ACCESS_REQUIRED",
                message="Only an Owner can modify an Owner account.",
                status_code=403,
            )
        if not actor_user.is_owner:
            if not target_roles.issubset({"receptionist", "stylist"}) or not target_roles:
                raise AppException(
                    code="ROLE_MANAGEMENT_RESTRICTED",
                    message="Branch Managers can only manage Receptionist and Stylist accounts.",
                    status_code=403,
                )
            has_org_scope = any(r.branch_id is None for r in actor_user.roles)
            accessible_branches = {r.branch_id for r in actor_user.roles if r.branch_id is not None}
            target_branches = {ubr.branch_id for ubr in user.branch_roles if ubr.branch_id}
            if not has_org_scope and not (target_branches & accessible_branches):
                raise AppException(
                    code="BRANCH_ACCESS_DENIED",
                    message="You can only manage staff accounts assigned to your branch.",
                    status_code=403,
                )

        prev_active = user.is_active
        user.is_active = is_active
        if not is_active:
            now = datetime.now(timezone.utc)
            tokens = (
                await db.execute(
                    select(RefreshToken).where(
                        RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
                    )
                )
            ).scalars().all()
            for t in tokens:
                t.revoked_at = now

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="user.status_updated",
                entity_type="user",
                entity_id=str(user_id),
                before_state={"is_active": prev_active},
                after_state={"is_active": is_active, "reason": reason},
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await commit_and_invalidate(db, "rbac:", f"auth:profile:{user_id}", "auth:", "staff:")
        bump_user_permission_version(user_id)
        users = await RbacService.list_users(db, organization_id)
        return next(u for u in users if u.id == user_id)

    @staticmethod
    async def list_user_overrides(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> List[UserPermissionOverride]:
        stmt = (
            select(UserPermissionOverride)
            .where(
                UserPermissionOverride.organization_id == organization_id,
                UserPermissionOverride.user_id == user_id,
            )
            .options(selectinload(UserPermissionOverride.permission))
            .order_by(UserPermissionOverride.created_at.desc())
        )
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def upsert_user_override(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        permission_code: str,
        branch_id: Optional[uuid.UUID],
        effect: str,
        reason: Optional[str],
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> UserPermissionOverride:
        if user_id == actor_user.id:
            raise AppException(
                code="SELF_MODIFICATION_FORBIDDEN",
                message="You cannot modify your own permission overrides.",
                status_code=400,
            )

        user_stmt = (
            select(User)
            .where(User.id == user_id, User.organization_id == organization_id, User.deleted_at.is_(None))
            .options(selectinload(User.branch_roles).joinedload(UserBranchRole.role))
        )
        target_user = (await db.execute(user_stmt)).scalar_one_or_none()
        if not target_user:
            raise AppException(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        target_is_owner = any(ubr.role and ubr.role.name == "owner" for ubr in target_user.branch_roles)
        valid, unknown, restricted = validate_permission_codes(
            [permission_code], allow_owner_only=target_is_owner
        )
        if unknown:
            raise AppException(
                code="UNKNOWN_PERMISSION",
                message=f"Unknown permission key: {permission_code}",
                status_code=400,
            )
        if restricted:
            raise AppException(
                code="OWNER_ONLY_PERMISSION_RESTRICTED",
                message=f"Owner-only permission '{permission_code}' cannot be granted to non-owner users.",
                status_code=400,
            )

        perm = (
            await db.execute(select(Permission).where(Permission.code == valid[0]))
        ).scalar_one_or_none()
        if not perm:
            raise AppException(code="UNKNOWN_PERMISSION", message="Permission not seeded.", status_code=400)

        existing_stmt = select(UserPermissionOverride).where(
            UserPermissionOverride.user_id == user_id,
            UserPermissionOverride.permission_id == perm.id,
            UserPermissionOverride.branch_id == branch_id,
        )
        ov = (await db.execute(existing_stmt)).scalar_one_or_none()
        before_state = {"effect": ov.effect, "reason": ov.reason} if ov else None
        if ov:
            ov.effect = effect
            ov.reason = reason
            ov.created_by_user_id = actor_user.id
        else:
            ov = UserPermissionOverride(
                organization_id=organization_id,
                user_id=user_id,
                permission_id=perm.id,
                branch_id=branch_id,
                effect=effect,
                reason=reason,
                created_by_user_id=actor_user.id,
            )
            db.add(ov)

        await db.flush()
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="user.override_updated",
                entity_type="user",
                entity_id=str(user_id),
                before_state=before_state,
                after_state={
                    "permission_code": perm.code,
                    "branch_id": str(branch_id) if branch_id else None,
                    "effect": effect,
                    "reason": reason,
                },
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await commit_and_invalidate(db, "rbac:", f"auth:profile:{user_id}", "auth:", "staff:")
        bump_user_permission_version(user_id)
        ov_res = await db.execute(
            select(UserPermissionOverride)
            .where(UserPermissionOverride.id == ov.id)
            .options(selectinload(UserPermissionOverride.permission))
        )
        return ov_res.scalar_one()

    @staticmethod
    async def delete_user_override(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        override_id: uuid.UUID,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        if user_id == actor_user.id:
            raise AppException(
                code="SELF_MODIFICATION_FORBIDDEN",
                message="You cannot modify your own permission overrides.",
                status_code=400,
            )
        stmt = (
            select(UserPermissionOverride)
            .where(
                UserPermissionOverride.id == override_id,
                UserPermissionOverride.user_id == user_id,
                UserPermissionOverride.organization_id == organization_id,
            )
            .options(selectinload(UserPermissionOverride.permission))
        )
        ov = (await db.execute(stmt)).scalar_one_or_none()
        if not ov:
            raise AppException(code="OVERRIDE_NOT_FOUND", message="Override not found.", status_code=404)

        before_state = {
            "permission_code": ov.permission.code if ov.permission else None,
            "branch_id": str(ov.branch_id) if ov.branch_id else None,
            "effect": ov.effect,
        }
        await db.delete(ov)
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="user.override_removed",
                entity_type="user",
                entity_id=str(user_id),
                before_state=before_state,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await commit_and_invalidate(db, "rbac:", f"auth:profile:{user_id}", "auth:", "staff:")
        bump_user_permission_version(user_id)

    @staticmethod
    async def reset_user_password(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        new_password: str,
        actor_user: UserSummary,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Sets/resets a staff user's password (Owner for non-owners; Branch Manager for branch receptionist/stylist)."""
        stmt = (
            select(User)
            .where(User.id == user_id, User.organization_id == organization_id, User.deleted_at.is_(None))
            .options(selectinload(User.branch_roles).joinedload(UserBranchRole.role))
        )
        user = (await db.execute(stmt)).scalar_one_or_none()
        if not user:
            raise AppException(code="USER_NOT_FOUND", message="User not found.", status_code=404)

        target_roles = {ubr.role.name for ubr in user.branch_roles if ubr.role}
        if "owner" in target_roles and actor_user.id != user_id:
            raise AppException(
                code="OWNER_ACCESS_REQUIRED",
                message="Owner credentials cannot be reset by another user.",
                status_code=403,
            )

        if not actor_user.is_owner:
            if not target_roles or not target_roles.issubset({"receptionist", "stylist"}):
                raise AppException(
                    code="ROLE_MANAGEMENT_RESTRICTED",
                    message="Branch Managers can only reset passwords for Receptionist and Stylist accounts.",
                    status_code=403,
                )
            has_org_scope = any(r.branch_id is None for r in actor_user.roles)
            accessible_branches = {r.branch_id for r in actor_user.roles if r.branch_id is not None}
            target_branches = {ubr.branch_id for ubr in user.branch_roles if ubr.branch_id}
            if not has_org_scope and not (target_branches & accessible_branches):
                raise AppException(
                    code="BRANCH_ACCESS_DENIED",
                    message="You can only reset passwords for staff assigned to your branch.",
                    status_code=403,
                )

        user.password_hash = hash_password(new_password)
        user.failed_login_count = 0
        user.locked_until = None

        now = datetime.now(timezone.utc)
        tokens = (
            await db.execute(
                select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            )
        ).scalars().all()
        for t in tokens:
            t.revoked_at = now

        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="user.password_reset_by_admin",
                entity_type="user",
                entity_id=str(user_id),
                after_state={"email": user.email},
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await commit_and_invalidate(db, "rbac:", f"auth:profile:{user_id}", "auth:", "staff:")
        bump_user_permission_version(user_id)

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
