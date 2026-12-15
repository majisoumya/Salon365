import { PortalRole, UserSummary } from "../types/auth";

export const PORTAL_METADATA: Record<
  PortalRole,
  { title: string; port: number; defaultPath: string; description: string }
> = {
  owner: {
    title: "Salon360 Owner Portal",
    port: 3001,
    defaultPath: "/dashboard",
    description: "Organization-wide administration, branches, roles, and analytics",
  },
  branch_manager: {
    title: "Salon360 Branch Manager",
    port: 3002,
    defaultPath: "/dashboard",
    description: "Branch operations, staff schedules, inventory, and register",
  },
  receptionist: {
    title: "Salon360 Front Desk",
    port: 3003,
    defaultPath: "/desk",
    description: "Appointments check-in/out, client directory, payments, and inbox",
  },
  stylist: {
    title: "Salon360 Stylist Workspace",
    port: 3004,
    defaultPath: "/schedule",
    description: "Personal appointment schedule, service status, and commissions",
  },
};

export const ROLE_PERMISSION_KEYS: Record<PortalRole, readonly string[]> = {
  owner: [
    "branches.manage",
    "branches.delete",
    "settings.manage",
    "users.manage",
    "roles.manage",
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
    "marketing.approve",
    "reports.view",
    "reports.finance",
    "reports.staff",
    "commissions.view",
    "commissions.manage",
    "ai.owner_assistant",
    "audit.read",
  ],
  branch_manager: [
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
  ],
  receptionist: [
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
  ],
  stylist: ["appointments.read", "appointments.status", "commissions.view"],
};

export function isOwnerUser(user: UserSummary | null): boolean {
  if (!user) return false;
  return (
    user.permissions.includes("*") ||
    user.roles.some((r) => r.role.toLowerCase() === "owner")
  );
}

export function hasRole(
  user: UserSummary | null,
  roleName: string,
  branchId?: string | null
): boolean {
  if (!user) return false;
  return user.roles.some((r) => {
    if (r.role.toLowerCase() !== roleName.toLowerCase()) return false;
    if (!branchId || !r.branch_id) return true;
    return r.branch_id === branchId;
  });
}

export function hasPermission(
  user: UserSummary | null,
  permissionCode: string,
  branchId?: string | null
): boolean {
  if (!user) return false;
  if (user.permissions.includes("*")) return true;
  if (
    user.roles.some(
      (r) => r.role.toLowerCase() === "owner" && (!r.branch_id || r.branch_id === branchId)
    )
  ) {
    return true;
  }
  if (branchId) {
    return user.roles.some((r) => {
      if (r.branch_id && r.branch_id !== branchId) return false;
      return r.permissions?.includes(permissionCode) || false;
    });
  }
  return user.permissions.includes(permissionCode);
}

export function hasPortalAccess(
  user: UserSummary | null,
  allowedRoles: PortalRole[]
): boolean {
  if (!user || !user.is_active || user.roles.length === 0) return false;
  return allowedRoles.some((role) => hasRole(user, role));
}

export function getAuthorizedPortals(user: UserSummary | null): PortalRole[] {
  if (!user || !user.is_active) return [];
  const valid: PortalRole[] = ["owner", "branch_manager", "receptionist", "stylist"];
  return valid.filter((role) => hasRole(user, role));
}
