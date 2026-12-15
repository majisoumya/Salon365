"""RBAC, User Management, and Audit Logging Schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class PermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    module: str
    description: Optional[str] = None


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: Optional[str] = None
    is_system: bool
    organization_id: Optional[uuid.UUID] = None
    permissions: List[PermissionRead] = Field(default_factory=list)


class RoleUpdatePermissionsRequest(BaseModel):
    permission_codes: List[str] = Field(
        ...,
        description="List of permission codes to assign to this role.",
    )


class RoleCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=50, description="Unique custom role name")
    description: Optional[str] = Field(None, max_length=255)
    permission_codes: List[str] = Field(
        default_factory=list,
        description="Initial known non-owner permission codes for this custom role.",
    )


class UserBranchRoleRead(BaseModel):
    id: uuid.UUID
    role_name: str
    branch_id: Optional[uuid.UUID] = None
    branch_name: Optional[str] = None
    created_at: Optional[datetime] = None


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    phone: Optional[str] = None
    full_name: str
    is_active: bool
    last_login_at: Optional[datetime] = None
    roles: List[UserBranchRoleRead] = Field(default_factory=list)


class UserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, description="Initial password (min 8 chars)")
    full_name: str = Field(..., min_length=2, max_length=255)
    phone: Optional[str] = None
    role_name: str = Field(..., description="Initial role (owner, branch_manager, receptionist, stylist)")
    branch_id: Optional[uuid.UUID] = Field(default=None, description="Optional branch ID or None for org-wide")


class AssignBranchRoleRequest(BaseModel):
    role_name: str = Field(..., description="Role to assign (e.g., branch_manager, receptionist, stylist)")
    branch_id: Optional[uuid.UUID] = Field(default=None, description="Branch ID or None for org-wide")


class UserStatusUpdateRequest(BaseModel):
    is_active: bool
    reason: Optional[str] = Field(default=None, max_length=255)


class UserOverrideRead(BaseModel):
    id: uuid.UUID
    permission_code: str
    branch_id: Optional[uuid.UUID] = None
    effect: Literal["allow", "deny"]
    reason: Optional[str] = None
    created_at: Optional[datetime] = None


class UserOverrideUpsertRequest(BaseModel):
    permission_code: str
    branch_id: Optional[uuid.UUID] = None
    effect: Literal["allow", "deny"]
    reason: Optional[str] = Field(default=None, max_length=255)


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    actor_type: str
    actor_id: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    before_state: Optional[Dict[str, Any]] = None
    after_state: Optional[Dict[str, Any]] = None
    ip_address: Optional[str] = None


class UserPasswordResetRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)
