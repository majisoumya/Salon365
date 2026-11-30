"""Authentication and RBAC Request/Response Schemas."""

import uuid
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., description="Staff email address")
    password: str = Field(..., min_length=6, description="Staff account password")


class RoleBranchAssignment(BaseModel):
    role: str = Field(..., description="Role name (e.g. owner, branch_manager, receptionist, stylist)")
    branch_id: Optional[uuid.UUID] = Field(default=None, description="Branch UUID or None for organization-wide")


class UserSummary(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    organization_id: uuid.UUID
    is_active: bool
    roles: List[RoleBranchAssignment] = Field(default_factory=list)
    permissions: List[str] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = Field(default="bearer")
    expires_in: int = Field(..., description="Access token expiration window in seconds")
    user: UserSummary
    refresh_token: Optional[str] = Field(default=None, description="Returned if cookie storage is bypassed")


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, description="Refresh token if not passed in HttpOnly cookie")


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, description="Refresh token to revoke if not in cookie")
