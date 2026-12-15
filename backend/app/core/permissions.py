"""Central Permission Registry, Baseline Role Mappings, and Effective Permission Resolution.

Authoritative source of truth for the 30 system permission keys, module groupings,
Owner-only capabilities, baseline role counts (Owner: 30, Branch Manager: 24,
Receptionist: 10, Stylist: 3), and deny-precedence effective permission evaluation.
"""

from dataclasses import dataclass
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple


@dataclass(frozen=True)
class PermissionDefinition:
    code: str
    module: str
    description: str
    owner_only: bool = False


PERMISSION_REGISTRY: Tuple[PermissionDefinition, ...] = (
    # Tenancy & Branches
    PermissionDefinition("branches.manage", "tenancy", "Create, update, and manage salon branches", owner_only=True),
    PermissionDefinition("branches.delete", "tenancy", "Delete or archive salon branches (Owner / Admin only)", owner_only=True),
    # Settings
    PermissionDefinition("settings.manage", "settings", "Manage organization and branch operational settings"),
    # Identity & RBAC
    PermissionDefinition("users.manage", "identity", "Create, view, and manage staff users and branch role assignments"),
    PermissionDefinition("roles.manage", "identity", "View and modify role permission matrices and definitions", owner_only=True),
    # Staff
    PermissionDefinition("staff.manage", "staff", "Manage staff profiles, schedules, leaves, and services"),
    # Catalogue
    PermissionDefinition("services.manage", "catalog", "Manage service catalogue, categories, and branch pricing"),
    # Appointments
    PermissionDefinition("appointments.read", "appointments", "View appointment calendar and details"),
    PermissionDefinition("appointments.write", "appointments", "Create, reschedule, and cancel appointments"),
    PermissionDefinition("appointments.status", "appointments", "Update appointment progress (check-in, in-service, complete)"),
    # Customers
    PermissionDefinition("customers.read", "customers", "View customer list, profile, and history"),
    PermissionDefinition("customers.write", "customers", "Create and edit customer records and notes"),
    # Payments
    PermissionDefinition("payments.read", "payments", "View payment transaction logs, invoices, and register summaries"),
    PermissionDefinition("payments.record", "payments", "Record counter payments (cash/UPI/card) and checkouts"),
    PermissionDefinition("payments.refund", "payments", "Authorize and process customer refunds"),
    # Wallet
    PermissionDefinition("wallet.read", "wallet", "View customer wallets, credit lots, and cancellation outcomes"),
    PermissionDefinition("wallet.adjust", "wallet", "Grant goodwill credits or manual debit adjustments to customer wallets"),
    PermissionDefinition("wallet.extend", "wallet", "Extend expiration dates of customer wallet credit lots"),
    # Inbox / Conversations
    PermissionDefinition("conversations.read", "inbox", "Read customer WhatsApp conversations and chat history"),
    PermissionDefinition("conversations.write", "inbox", "Send messages and reply to customers in live WhatsApp chat"),
    # Inventory
    PermissionDefinition("inventory.manage", "inventory", "Manage inventory catalogue, stock movements, and alerts"),
    # Marketing
    PermissionDefinition("marketing.manage", "marketing", "Manage marketing campaigns, segments, and promotions"),
    PermissionDefinition("marketing.approve", "marketing", "Approve and authorize bulk marketing campaigns and promotional offers", owner_only=True),
    # Reports
    PermissionDefinition("reports.view", "reports", "View operational dashboard KPIs and appointment statistics"),
    PermissionDefinition("reports.finance", "reports", "View revenue analytics, collections, and financial reports"),
    PermissionDefinition("reports.staff", "reports", "View staff performance and utilisation reports"),
    # Commissions
    PermissionDefinition("commissions.view", "commissions", "View staff commission earnings and accruals"),
    PermissionDefinition("commissions.manage", "commissions", "Approve and mark staff commissions as paid"),
    # AI & Audit
    PermissionDefinition("ai.owner_assistant", "ai", "Access AI owner assistant chat and business summaries", owner_only=True),
    PermissionDefinition("audit.read", "audit", "Inspect system security and administrative audit logs", owner_only=True),
)

PERMISSIONS_BY_CODE: Dict[str, PermissionDefinition] = {p.code: p for p in PERMISSION_REGISTRY}
ALL_PERMISSION_CODES: FrozenSet[str] = frozenset(PERMISSIONS_BY_CODE.keys())
OWNER_ONLY_PERMISSIONS: FrozenSet[str] = frozenset(
    p.code for p in PERMISSION_REGISTRY if p.owner_only
)

BASELINE_ROLE_PERMISSIONS: Dict[str, FrozenSet[str]] = {
    "owner": ALL_PERMISSION_CODES,  # 30 permissions
    "branch_manager": frozenset({
        "settings.manage",
        "users.manage",
        "staff.manage",
        "services.manage",
        "appointments.read",
        "appointments.write",
        "appointments.status",
        "customers.read",
        "customers.write",
        "payments.read",
        "payments.record",
        "payments.refund",
        "wallet.read",
        "wallet.adjust",
        "wallet.extend",
        "conversations.read",
        "conversations.write",
        "inventory.manage",
        "marketing.manage",
        "reports.view",
        "reports.finance",
        "reports.staff",
        "commissions.view",
        "commissions.manage",
    }),  # 24 permissions
    "receptionist": frozenset({
        "appointments.read",
        "appointments.write",
        "appointments.status",
        "customers.read",
        "customers.write",
        "payments.read",
        "payments.record",
        "wallet.read",
        "conversations.read",
        "conversations.write",
    }),  # 10 permissions
    "stylist": frozenset({
        "appointments.read",
        "appointments.status",
        "commissions.view",
    }),  # 3 permissions
}


def is_known_permission(code: str) -> bool:
    return code in PERMISSIONS_BY_CODE


def validate_permission_codes(
    codes: Iterable[str],
    *,
    allow_owner_only: bool = False,
) -> Tuple[List[str], List[str], List[str]]:
    """
    Validates requested permission codes against the central registry.
    Returns (valid_codes, unknown_codes, restricted_owner_only_codes).
    """
    valid: List[str] = []
    unknown: List[str] = []
    restricted: List[str] = []
    seen: Set[str] = set()

    for raw in codes:
        code = raw.strip()
        if not code or code in seen:
            continue
        seen.add(code)
        if code not in PERMISSIONS_BY_CODE:
            unknown.append(code)
        elif not allow_owner_only and code in OWNER_ONLY_PERMISSIONS:
            restricted.append(code)
        else:
            valid.append(code)

    return valid, unknown, restricted


def resolve_effective_permissions(
    role_grants: Iterable[str],
    allow_overrides: Optional[Iterable[str]] = None,
    deny_overrides: Optional[Iterable[str]] = None,
) -> Set[str]:
    """
    Resolves effective permissions using default-deny + deny-precedence:
    effective = (known(role_grants) | known(allow_overrides)) - known(deny_overrides)
    Wildcard '*' is preserved only if not explicitly denied per-code.
    """
    effective: Set[str] = set()
    for code in role_grants:
        if code == "*" or code in PERMISSIONS_BY_CODE:
            effective.add(code)
    if allow_overrides:
        for code in allow_overrides:
            if code in PERMISSIONS_BY_CODE:
                effective.add(code)
    if deny_overrides:
        for code in deny_overrides:
            effective.discard(code)
    return effective


# In-memory monotonic permission revision store (per organization & per user)
_org_permission_versions: Dict[str, int] = {}
_user_permission_versions: Dict[str, int] = {}


def get_permission_version(organization_id, user_id) -> str:
    org_v = _org_permission_versions.get(str(organization_id), 1)
    user_v = _user_permission_versions.get(str(user_id), 0)
    return f"{org_v}.{user_v}"


def bump_org_permission_version(organization_id) -> str:
    key = str(organization_id)
    _org_permission_versions[key] = _org_permission_versions.get(key, 1) + 1
    return str(_org_permission_versions[key])


def bump_user_permission_version(user_id) -> str:
    key = str(user_id)
    _user_permission_versions[key] = _user_permission_versions.get(key, 0) + 1
    return str(_user_permission_versions[key])
