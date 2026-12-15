"use client";

import React from "react";
import { PortalShell, NavItemConfig } from "@salon360/portal-shared";

const NAV_ITEMS: NavItemConfig[] = [
  { name: "Branch Overview", href: "/dashboard", permission: "reports.view" },
  { name: "Appointments", href: "/appointments", permission: "appointments.read" },
  { name: "Staff & Schedules", href: "/staff", permission: "staff.manage" },
  { name: "Staff Logins", href: "/team-access", permission: "users.manage" },
  { name: "Customers", href: "/customers", permission: "customers.read" },
  { name: "Services & Pricing", href: "/services", permission: "services.manage" },
  { name: "Inventory", href: "/inventory", permission: "inventory.manage" },
  { name: "Billing & Register", href: "/payments", permission: "payments.read" },
  { name: "Wallets", href: "/wallets", permission: "wallet.read" },
  { name: "WhatsApp Inbox", href: "/inbox", permission: "conversations.read" },
  { name: "Marketing", href: "/marketing", permission: "marketing.manage" },
  { name: "Commissions", href: "/commissions", permission: "commissions.view" },
  { name: "Reports", href: "/reports", permission: "reports.view" },
  { name: "Branch Settings", href: "/settings", permission: "settings.manage" },
];

export default function RolePortalLayout({ children }: { children: React.ReactNode }) {
  return (
    <PortalShell
      portalTitle="Salon360 Branch Manager Portal"
      portalBadge="Branch Manager"
      navItems={NAV_ITEMS}
    >
      {children}
    </PortalShell>
  );
}
