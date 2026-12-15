"use client";

import React from "react";
import { PortalShell, NavItemConfig } from "@salon360/portal-shared";

const NAV_ITEMS: NavItemConfig[] = [
  { name: "Dashboard", href: "/dashboard", permission: "appointments.read" },
  { name: "My Appointments", href: "/appointments", permission: "appointments.read" },
  { name: "My Schedule", href: "/schedule", permission: "appointments.read" },
  { name: "Appointment History", href: "/history", permission: "appointments.read" },
  { name: "Notifications", href: "/notifications", permission: "appointments.read" },
  { name: "Customers", href: "/customers", permission: "customers.read" },
  { name: "My Commissions", href: "/commissions", permission: "commissions.view" },
  { name: "My Profile", href: "/profile", permission: "appointments.read" },
];

export default function RolePortalLayout({ children }: { children: React.ReactNode }) {
  return (
    <PortalShell
      portalTitle="Salon360 Stylist Portal"
      portalBadge="Stylist"
      navItems={NAV_ITEMS}
    >
      {children}
    </PortalShell>
  );
}
