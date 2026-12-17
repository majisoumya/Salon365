"""Domain ORM Models Registry."""

from app.db.base import Base
from app.models.tenancy import Organization, Branch, BranchHours, BranchClosure
from app.models.identity import User, Role, Permission, RolePermission, UserBranchRole, UserPermissionOverride, RefreshToken
from app.models.settings import BusinessSetting
from app.models.audit import AuditLog, IdempotencyKey
from app.models.catalog import ServiceCategory, Service, BranchService, ServicePrice
from app.models.staff import Staff, StaffSchedule, StaffLeave, StaffService
from app.models.customer import Customer, CustomerPreference, CustomerNote
from app.models.appointment import Appointment, AppointmentService, AppointmentStatusHistory
from app.models.pricing import PricingRule
from app.models.payment import (
    Payment,
    PaymentReconciliationException,
    PaymentTransaction,
    Refund,
    WebhookEvent,
)
from app.models.wallet import CancellationRecord, Wallet, WalletTransaction
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.models.notification import EmailJob, Notification
from app.models.marketing import Campaign, CampaignRecipient, CustomerSegment, RetentionRule
from app.models.loyalty import (
    CustomerMembership,
    CustomerPackage,
    LoyaltyAccount,
    LoyaltyTransaction,
    MembershipPlan,
    PackagePlan,
    PackageTransaction,
    Referral,
)
from app.models.inventory import (
    InventoryAlert,
    InventoryProduct,
    InventoryTransaction,
    ProductConsumption,
    ServiceProduct,
)
from app.models.commission import CommissionRule, StaffCommission
from app.models.ai import (
    AIActionLog,
    AIPendingAction,
    ExecutiveBriefingRun,
    ExecutiveBriefingSchedule,
    KnowledgeArticle,
    OwnerAssistantPendingAction,
    OwnerAssistantSession,
)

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
    "PricingRule",
    "Payment",
    "PaymentTransaction",
    "WebhookEvent",
    "Refund",
    "PaymentReconciliationException",
    "Wallet",
    "WalletTransaction",
    "CancellationRecord",
    "WhatsAppConversation",
    "WhatsAppMessage",
    "Notification",
    "CustomerSegment",
    "RetentionRule",
    "Campaign",
    "CampaignRecipient",
    "LoyaltyAccount",
    "LoyaltyTransaction",
    "MembershipPlan",
    "CustomerMembership",
    "PackagePlan",
    "CustomerPackage",
    "PackageTransaction",
    "Referral",
    "InventoryProduct",
    "InventoryTransaction",
    "ServiceProduct",
    "ProductConsumption",
    "InventoryAlert",
    "CommissionRule",
    "StaffCommission",
    "AIActionLog",
    "AIPendingAction",
    "KnowledgeArticle",
    "OwnerAssistantSession",
    "OwnerAssistantPendingAction",
    "ExecutiveBriefingSchedule",
    "ExecutiveBriefingRun",
]
