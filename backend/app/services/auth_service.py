"""Authentication Service: Staff Authentication, Session Lifecycle, and RBAC Resolution."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Set, Tuple

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import AppException
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.audit import AuditLog
from app.models.identity import Permission, RefreshToken, Role, User, UserBranchRole, UserPermissionOverride
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.password_reset_service import PasswordResetService


class AuthService:
    """Handles staff login, lockout, token issuance, refresh rotation, and revocation."""

    @staticmethod
    async def authenticate_staff(
        db: AsyncSession,
        email: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        portal: str | None = None,
    ) -> Tuple[str, str, UserSummary]:
        settings = get_settings()
        now = datetime.now(timezone.utc)

        # 1. Look up user by lowercase email
        stmt = (
            select(User)
            .where(func.lower(User.email) == email.lower().strip())
            .options(
                selectinload(User.branch_roles)
                .joinedload(UserBranchRole.role)
                .selectinload(Role.permissions),
                selectinload(User.permission_overrides).selectinload(UserPermissionOverride.permission),
            )
        )
        result = await db.execute(stmt)
        user = result.scalar_one_or_none()

        if not user:
            # Constant-time dummy verify to defend against timing attacks
            verify_password(
                password,
                "$argon2id$v=19$m=65536,t=3,p=4$dummyhashdummyhashdummyhashdummyhash$dummyhash",
            )
            raise AppException(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        # 2. Account active & soft-delete check
        if not user.is_active or user.deleted_at is not None:
            raise AppException(
                code="INACTIVE_ACCOUNT",
                message="This account has been deactivated. Please contact your salon administrator.",
                status_code=403,
            )

        # 3. Account lockout check (5 failures -> 15 min lockout)
        if user.locked_until and user.locked_until > now:
            remaining_mins = max(1, int((user.locked_until - now).total_seconds() / 60))
            raise AppException(
                code="ACCOUNT_LOCKED",
                message=f"Account is temporarily locked due to multiple failed login attempts. Please try again in {remaining_mins} minute(s).",
                status_code=403,
                details={"remaining_minutes": remaining_mins},
            )

        # 4. Verify password
        if not verify_password(password, user.password_hash):
            user.failed_login_count += 1
            if user.failed_login_count >= settings.LOGIN_MAX_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)

            # Audit failure
            audit = AuditLog(
                organization_id=user.organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="auth.login_failed",
                entity_type="user",
                entity_id=str(user.id),
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.add(audit)
            await db.commit()

            raise AppException(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        # 5. Reset failure counters on successful login
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now

        # 6. Resolve roles and permissions
        user_summary = AuthService._build_user_summary(user)

        # 6b. Enforce unassigned-account and strict server-verified portal access
        if portal is not None:
            if not user_summary.roles:
                db.add(
                    AuditLog(
                        organization_id=user.organization_id,
                        actor_type="user",
                        actor_id=str(user.id),
                        action="auth.login_denied_unassigned",
                        entity_type="user",
                        entity_id=str(user.id),
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )
                )
                await db.commit()
                raise AppException(
                    code="UNASSIGNED_ACCOUNT",
                    message="Your account has no assigned role or branch access. Please contact your administrator.",
                    status_code=403,
                )

            if not user_summary.has_role(portal):
                authorized_portals = sorted(
                    {
                        r.role
                        for r in user_summary.roles
                        if r.role in {"owner", "branch_manager", "receptionist", "stylist"}
                    }
                )
                db.add(
                    AuditLog(
                        organization_id=user.organization_id,
                        actor_type="user",
                        actor_id=str(user.id),
                        action="auth.portal_denied",
                        entity_type="user",
                        entity_id=str(user.id),
                        after_state={
                            "requested_portal": portal,
                            "authorized_portals": authorized_portals,
                        },
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )
                )
                await db.commit()
                raise AppException(
                    code="PORTAL_ACCESS_DENIED",
                    message=f"Access denied: your account is not authorized for the {portal.replace('_', ' ').title()} Portal.",
                    status_code=403,
                    details={
                        "requested_portal": portal,
                        "authorized_portals": authorized_portals,
                    },
                )

        # 7. Generate short-lived access token
        roles_claim = [
            {"role": r.role, "branch_id": str(r.branch_id) if r.branch_id else None}
            for r in user_summary.roles
        ]
        access_token = create_access_token(
            subject=str(user.id),
            org_id=str(user.organization_id),
            roles=roles_claim,
        )

        # 8. Issue rotating refresh token (stored as SHA-256 hash)
        raw_refresh_token = generate_refresh_token()
        refresh_row = RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh_token),
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        )
        db.add(refresh_row)

        # 9. Audit success
        audit = AuditLog(
            organization_id=user.organization_id,
            actor_type="user",
            actor_id=str(user.id),
            action="auth.login_success",
            entity_type="user",
            entity_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)
        await db.commit()

        return access_token, raw_refresh_token, user_summary

    @staticmethod
    async def refresh_session(
        db: AsyncSession,
        raw_refresh_token: str,
    ) -> Tuple[str, str, UserSummary]:
        """Rotates the refresh token and returns a fresh access token."""
        settings = get_settings()
        now = datetime.now(timezone.utc)

        if not raw_refresh_token or not raw_refresh_token.strip():
            raise AppException(
                code="INVALID_SESSION",
                message="No refresh token provided.",
                status_code=401,
            )

        token_hash = hash_token(raw_refresh_token.strip())

        # Look up token
        stmt = (
            select(RefreshToken)
            .where(RefreshToken.token_hash == token_hash)
            .options(
                selectinload(RefreshToken.user)
                .selectinload(User.branch_roles)
                .joinedload(UserBranchRole.role)
                .selectinload(Role.permissions),
                selectinload(RefreshToken.user)
                .selectinload(User.permission_overrides)
                .selectinload(UserPermissionOverride.permission),
            )
        )
        res = await db.execute(stmt)
        token_record = res.scalar_one_or_none()

        if not token_record:
            raise AppException(
                code="INVALID_SESSION",
                message="Session is invalid or has expired. Please log in again.",
                status_code=401,
            )

        # Token Reuse Detection (Replay attack defense)
        if token_record.revoked_at is not None:
            # Revoke all tokens for this user immediately
            revoke_all_stmt = (
                select(RefreshToken)
                .where(RefreshToken.user_id == token_record.user_id)
                .where(RefreshToken.revoked_at.is_(None))
            )
            all_res = await db.execute(revoke_all_stmt)
            for active_token in all_res.scalars().all():
                active_token.revoked_at = now
            await db.commit()

            raise AppException(
                code="TOKEN_REVOKED",
                message="Security alert: Token reuse detected. Your session has been terminated.",
                status_code=401,
            )

        # Expiry check
        if token_record.expires_at < now:
            token_record.revoked_at = now
            await db.commit()
            raise AppException(
                code="SESSION_EXPIRED",
                message="Your session has expired. Please log in again.",
                status_code=401,
            )

        user = token_record.user
        if not user or not user.is_active or user.deleted_at is not None:
            raise AppException(
                code="INACTIVE_ACCOUNT",
                message="Account is inactive.",
                status_code=403,
            )

        # 1. Revoke the presented token (Rotation)
        token_record.revoked_at = now

        # 2. Issue a brand new refresh token
        new_raw_token = generate_refresh_token()
        new_token_record = RefreshToken(
            user_id=user.id,
            token_hash=hash_token(new_raw_token),
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        )
        db.add(new_token_record)

        # 3. Issue new access token
        user_summary = AuthService._build_user_summary(user)
        roles_claim = [
            {"role": r.role, "branch_id": str(r.branch_id) if r.branch_id else None}
            for r in user_summary.roles
        ]
        new_access_token = create_access_token(
            subject=str(user.id),
            org_id=str(user.organization_id),
            roles=roles_claim,
        )

        await db.commit()
        return new_access_token, new_raw_token, user_summary

    @staticmethod
    async def logout_staff(db: AsyncSession, raw_refresh_token: Optional[str]) -> None:
        """Revokes the given refresh token on logout."""
        if not raw_refresh_token:
            return
        now = datetime.now(timezone.utc)
        token_hash = hash_token(raw_refresh_token.strip())

        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        res = await db.execute(stmt)
        token_record = res.scalar_one_or_none()
        if token_record and token_record.revoked_at is None:
            token_record.revoked_at = now
            await db.commit()
            from app.core.cache import app_cache
            app_cache.delete(f"auth:profile:{token_record.user_id}")

    @staticmethod
    async def get_user_profile(db: AsyncSession, user_id: uuid.UUID) -> UserSummary:
        """Fetches complete user profile with resolved roles and permissions (30s TTL cached)."""
        from app.core.cache import cached_fetch

        async def _load() -> UserSummary:
            stmt = (
                select(User)
                .where(User.id == user_id)
                .options(
                    selectinload(User.branch_roles)
                    .joinedload(UserBranchRole.role)
                    .selectinload(Role.permissions),
                    selectinload(User.permission_overrides).selectinload(UserPermissionOverride.permission),
                )
            )
            res = await db.execute(stmt)
            user = res.scalar_one_or_none()
            if not user or not user.is_active or user.deleted_at is not None:
                raise AppException(code="USER_NOT_FOUND", message="User not found or inactive.", status_code=404)
            return AuthService._build_user_summary(user)

        return await cached_fetch(db, f"auth:profile:{user_id}", 300.0, _load)

    @staticmethod
    def _build_user_summary(user: User) -> UserSummary:
        """
        Resolves UserSummary with distinct permissions across assigned roles and explicit
        per-user allow/deny overrides (explicit deny takes precedence over role grants).
        """
        from app.core.permissions import get_permission_version, resolve_effective_permissions

        role_assignments: List[RoleBranchAssignment] = []
        permissions_set: Set[str] = set()
        org_allows: Set[str] = set()
        org_denies: Set[str] = set()
        branch_allows: dict[str, Set[str]] = {}
        branch_denies: dict[str, Set[str]] = {}

        raw_overrides = getattr(user, "permission_overrides", None) or []
        for ov in raw_overrides:
            perm_obj = getattr(ov, "permission", None)
            code = perm_obj.code if perm_obj else None
            if not code:
                continue
            b_key = str(ov.branch_id) if getattr(ov, "branch_id", None) else None
            if ov.effect == "deny":
                if b_key:
                    branch_denies.setdefault(b_key, set()).add(code)
                else:
                    org_denies.add(code)
            elif ov.effect == "allow":
                if b_key:
                    branch_allows.setdefault(b_key, set()).add(code)
                else:
                    org_allows.add(code)

        for ubr in user.branch_roles:
            if ubr.role:
                role_perms: List[str] = [p.code for p in ubr.role.permissions]
                if ubr.role.name == "owner":
                    role_perms.append("*")
                    permissions_set.add("*")
                for p in ubr.role.permissions:
                    permissions_set.add(p.code)

                b_key = str(ubr.branch_id) if ubr.branch_id else None
                effective_role_perms = resolve_effective_permissions(
                    role_perms,
                    allow_overrides=org_allows | (branch_allows.get(b_key, set()) if b_key else set()),
                    deny_overrides=org_denies | (branch_denies.get(b_key, set()) if b_key else set()),
                )

                role_assignments.append(
                    RoleBranchAssignment(
                        role=ubr.role.name,
                        branch_id=ubr.branch_id,
                        permissions=sorted(effective_role_perms),
                    )
                )

        effective_aggregate = resolve_effective_permissions(
            permissions_set,
            allow_overrides=org_allows,
            deny_overrides=org_denies,
        )

        return UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            organization_id=user.organization_id,
            is_active=user.is_active,
            roles=role_assignments,
            permissions=sorted(effective_aggregate),
            denied_permissions=sorted(org_denies),
            branch_denied_permissions={k: sorted(v) for k, v in branch_denies.items()},
            permission_version=get_permission_version(user.organization_id, user.id),
        )

    @staticmethod
    async def request_password_reset(db: AsyncSession, email: str) -> dict:
        """Issues an OTP reset challenge for an active staff/admin user without enumerating accounts."""
        stmt = select(User).where(func.lower(User.email) == email.lower().strip())
        res = await db.execute(stmt)
        user = res.scalar_one_or_none()

        is_eligible = bool(user and user.is_active and user.deleted_at is None)
        return await PasswordResetService.issue_challenge(
            subject_id=str(user.id) if is_eligible and user else None,
            org_id=str(user.organization_id) if is_eligible and user else None,
            token_type="staff_pw_reset",
            current_password_hash=user.password_hash if is_eligible and user else None,
            recipient_email=user.email if is_eligible and user else None,
            recipient_name=user.full_name if is_eligible and user else None,
        )

    @staticmethod
    async def reset_password(
        db: AsyncSession,
        challenge_token: str,
        otp: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Verifies OTP challenge, updates staff password, clears lockouts, and revokes active refresh sessions."""
        sub, pw_fp, jti, exp_ts = PasswordResetService.verify_challenge(
            challenge_token=challenge_token,
            otp=otp,
            expected_token_type="staff_pw_reset",
        )
        try:
            user_uuid = uuid.UUID(sub)
        except ValueError:
            raise AppException(code="INVALID_RESET_TOKEN", message="Invalid reset session.", status_code=400)

        res = await db.execute(select(User).where(User.id == user_uuid))
        user = res.scalar_one_or_none()
        if not user or not user.is_active or user.deleted_at is not None:
            raise AppException(
                code="INACTIVE_ACCOUNT",
                message="Account is not active or could not be found.",
                status_code=403,
            )

        PasswordResetService.assert_password_fingerprint(user.password_hash, pw_fp)

        now = datetime.now(timezone.utc)
        user.password_hash = hash_password(new_password)
        user.failed_login_count = 0
        user.locked_until = None

        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )

        db.add(
            AuditLog(
                organization_id=user.organization_id,
                actor_type="user",
                actor_id=str(user.id),
                action="auth.password_reset",
                entity_type="user",
                entity_id=str(user.id),
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await db.commit()
        PasswordResetService.consume_jti(jti, exp_ts)

        from app.core.cache import app_cache
        app_cache.delete(f"auth:profile:{user.id}")
