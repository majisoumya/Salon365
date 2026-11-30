"""Domain ORM Models Registry."""

from app.db.base import Base
from app.models.tenancy import Organization, Branch, BranchHours, BranchClosure
from app.models.identity import User, Role, Permission, RolePermission, UserBranchRole, RefreshToken
from app.models.settings import BusinessSetting
from app.models.audit import AuditLog, IdempotencyKey
from app.models.catalog import ServiceCategory, Service, BranchService, ServicePrice
from app.models.staff import Staff, StaffSchedule, StaffLeave, StaffService
from app.models.customer import Customer, CustomerPreference, CustomerNote
from app.models.appointment import Appointment, AppointmentService, AppointmentStatusHistory

__all__ = [
    "Base",
    "Organization",
    "Branch",
    "BranchHours",
    "BranchClosure",
    "User",
    "Role",
    "Permission",
    "RolePermission",
    "UserBranchRole",
    "RefreshToken",
    "BusinessSetting",
    "AuditLog",
    "IdempotencyKey",
    "ServiceCategory",
    "Service",
    "BranchService",
    "ServicePrice",
    "Staff",
    "StaffSchedule",
    "StaffLeave",
    "StaffService",
    "Customer",
    "CustomerPreference",
    "CustomerNote",
    "Appointment",
    "AppointmentService",
    "AppointmentStatusHistory",
]
