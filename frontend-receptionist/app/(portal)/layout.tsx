"use client";

import React from "react";
import { PortalShell, NavItemConfig } from "@salon360/portal-shared";

const NAV_ITEMS: NavItemConfig[] = [
  { name: "Front Desk", href: "/desk", permission: "appointments.read" },
  { name: "Appointments", href: "/appointments", permission: "appointments.read" },
  { name: "Customers", href: "/customers", permission: "customers.read" },
  { name: "Payments & Counter", href: "/payments", permission: "payments.read" },
  { name: "Wallets", href: "/wallets", permission: "wallet.read" },
  { name: "WhatsApp Inbox", href: "/inbox", permission: "conversations.read" },
];

export default function RolePortalLayout({ children }: { children: React.ReactNode }) {
  return (
    <PortalShell
      portalTitle="Salon360 Receptionist Portal"
      portalBadge="Front Desk"
      navItems={NAV_ITEMS}
    >
      {children}
    </PortalShell>
  );
}
