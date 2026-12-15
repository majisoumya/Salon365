"""Authentication and RBAC Request/Response Schemas."""

import uuid
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., description="Staff email address")
    password: str = Field(..., min_length=6, description="Staff account password")
    portal: Optional[Literal["owner", "branch_manager", "receptionist", "stylist"]] = Field(
        default=None,
        description="Optional portal identifier for strict server-side role-to-portal enforcement.",
    )


class RoleBranchAssignment(BaseModel):
    role: str = Field(..., description="Role name (e.g. owner, branch_manager, receptionist, stylist)")
    branch_id: Optional[uuid.UUID] = Field(default=None, description="Branch UUID or None for organization-wide")
    permissions: List[str] = Field(default_factory=list, description="Permissions granted by this specific role assignment")


class UserSummary(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    organization_id: uuid.UUID
    is_active: bool
    roles: List[RoleBranchAssignment] = Field(default_factory=list)
    permissions: List[str] = Field(default_factory=list, description="Aggregate of all distinct permissions across roles")
    denied_permissions: List[str] = Field(default_factory=list, description="Explicit org-wide denied permissions")
    branch_denied_permissions: Dict[str, List[str]] = Field(
        default_factory=dict, description="Explicit branch-scoped denied permissions keyed by branch UUID"
    )
    permission_version: str = Field(
        default="1.0", description="Monotonic permission revision for prompt portal refresh"
    )

    @property
    def is_owner(self) -> bool:
        """Returns True if user holds the organization owner role or wildcard permissions."""
        return "*" in self.permissions or any(r.role == "owner" for r in self.roles)

    def can_access_branch(self, branch_id: uuid.UUID) -> bool:
        """Returns True if user is Owner or has an org-wide or matching branch role assignment."""
        if self.is_owner:
            return True
        return any(r.branch_id is None or r.branch_id == branch_id for r in self.roles)

    def has_role(self, role_name: str, branch_id: Optional[uuid.UUID] = None) -> bool:
        """Checks if user possesses a specific role, either org-wide or for a branch."""
        for r in self.roles:
            if r.role == role_name:
                if branch_id is None or r.branch_id is None or r.branch_id == branch_id:
                    return True
        return False

    def has_permission(self, permission_code: str, branch_id: Optional[uuid.UUID] = None) -> bool:
        """
        Evaluates whether user holds the requested permission.
        - Explicit deny overrides ALWAYS take precedence (org-wide or matching branch).
        - Owner holds '*' (full system access) unless explicitly denied.
        - If branch_id is supplied, checks org-wide role (branch_id=None) or matching branch role.
        - Default-deny if no grant matches.
        """
        if permission_code in self.denied_permissions:
            return False
        if branch_id is not None and permission_code in self.branch_denied_permissions.get(str(branch_id), []):
            return False

        if "*" in self.permissions:
            return True

        if any(r.role == "owner" and (r.branch_id is None or r.branch_id == branch_id) for r in self.roles):
            return True

        if branch_id is not None:
            for r in self.roles:
                if r.branch_id is None or r.branch_id == branch_id:
                    if "*" in r.permissions or permission_code in r.permissions:
                        return True
            return False
        else:
            return permission_code in self.permissions


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = Field(default="bearer")
    expires_in: int = Field(..., description="Access token expiration window in seconds")
    user: UserSummary
    refresh_token: Optional[str] = Field(default=None, description="Returned if cookie storage is bypassed")


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, description="Refresh token if not passed in HttpOnly cookie")
    portal: Optional[Literal["owner", "branch_manager", "receptionist", "stylist"]] = Field(
        default=None,
        description="Optional portal identifier to isolate per-portal refresh cookies.",
    )


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, description="Refresh token to revoke if not in cookie")
    portal: Optional[Literal["owner", "branch_manager", "receptionist", "stylist"]] = Field(
        default=None,
        description="Optional portal identifier to clear per-portal refresh cookie.",
    )


class PasswordResetChallengeResponse(BaseModel):
    message: str
    challenge_token: str
    expires_in_seconds: int
    delivery_channel: str
    dev_otp: Optional[str] = Field(
        default=None,
        description="Exposed only in non-production environments when SMTP is unconfigured.",
    )


class StaffForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., description="Registered staff or owner work email")


class StaffResetPasswordRequest(BaseModel):
    challenge_token: str = Field(..., min_length=10)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(..., min_length=8, max_length=128)


class StaffPasswordResetResponse(BaseModel):
    status: str = Field(default="password_reset")
    message: str
