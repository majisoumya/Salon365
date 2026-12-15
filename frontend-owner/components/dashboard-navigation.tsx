"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { prefetchSectionData } from "@/lib/admin-cache";
import {
  LayoutDashboard,
  Calendar,
  Users,
  Scissors,
  UserCheck,
  CreditCard,
  Package,
  Megaphone,
  BarChart3,
  ShieldCheck,
  Settings,
  LogOut,
  Building2,
  MapPin,
  ChevronDown,
} from "lucide-react";

interface NavItem {
  name: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  permission?: string;
  ownerOnly?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  {
    name: "Overview",
    href: "/dashboard",
    icon: LayoutDashboard,
  },
  {
    name: "Branches & Settings",
    href: "/branches",
    icon: Building2,
    permission: "settings.manage",
  },
  {
    name: "Appointments",
    href: "/appointments",
    icon: Calendar,
    permission: "appointments.read",
  },
  {
    name: "Customers",
    href: "/customers",
    icon: Users,
    permission: "customers.read",
  },
  {
    name: "Services",
    href: "/services",
    icon: Scissors,
    permission: "services.manage",
  },
  {
    name: "Staff",
    href: "/staff",
    icon: UserCheck,
    permission: "staff.manage",
  },
  {
    name: "Billing & Payments",
    href: "/payments",
    icon: CreditCard,
    permission: "payments.read",
  },
  {
    name: "Inventory",
    href: "/inventory",
    icon: Package,
    permission: "inventory.manage",
  },
  {
    name: "Marketing",
    href: "/marketing",
    icon: Megaphone,
    permission: "marketing.manage",
  },
  {
    name: "Reports",
    href: "/reports",
    icon: BarChart3,
    permission: "reports.view",
  },
  {
    name: "Roles & Permissions",
    href: "/roles",
    icon: ShieldCheck,
    permission: "roles.manage",
  },
];

export function DashboardSidebar() {
  const pathname = usePathname();
  const { user, token, logout, hasPermission, isOwner } = useAuth();
  const { branches, activeBranch, setActiveBranchId, isLoadingBranches } = useBranch();
  const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

  // Pre-warm core admin sections in background for 1-touch instant navigation
  useEffect(() => {
    if (!user || !token) return;
    const timer = setTimeout(() => {
      ["/dashboard", "/appointments", "/customers", "/services", "/staff"].forEach((href) => {
        prefetchSectionData(href, apiBase, token, activeBranch?.id);
      });
    }, 350);
    return () => clearTimeout(timer);
  }, [user, token, activeBranch?.id, apiBase]);

  if (!user) return null;

  // Filter items based on user's granted permissions
  const visibleItems = NAV_ITEMS.filter((item) => {
    if (isOwner) return true;
    if (item.ownerOnly) return false;
    if (!item.permission) return true;
    return hasPermission(item.permission);
  });

  return (
    <aside className="w-64 bg-card border-r border-border flex flex-col shrink-0 min-h-screen">
      {/* Brand Header */}
      <div className="p-4 border-b border-border flex items-center space-x-3">
        <div className="w-9 h-9 rounded-xl bg-primary text-primary-foreground font-black flex items-center justify-center text-sm shadow-sm">
          S360
        </div>
        <div>
          <h2 className="text-sm font-bold leading-tight">Salon360</h2>
          <p className="text-[10px] text-muted-foreground uppercase tracking-wider font-semibold">
            Multi-Branch Suite
          </p>
        </div>
      </div>

      {/* User Info Capsule */}
      <div className="p-3 mx-3 my-2.5 rounded-xl bg-muted/60 border border-border/60">
        <p className="text-xs font-semibold truncate text-foreground">{user.full_name}</p>
        <p className="text-[10px] text-muted-foreground truncate">{user.email}</p>
        <div className="mt-1.5 flex items-center gap-1.5">
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-primary/10 text-primary">
            {user.roles[0]?.role || "Staff"}
          </span>
          <span className="text-[10px] text-muted-foreground truncate">
            {user.roles[0]?.branch_id ? "Branch Scoped" : "Org-Wide"}
          </span>
        </div>
      </div>

      {/* Active Branch Selector */}
      <div className="px-3 pb-2">
        <label className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground px-1 block mb-1">
          Active Branch Context
        </label>
        {isLoadingBranches ? (
          <div className="p-2 rounded-xl bg-muted text-[11px] text-muted-foreground animate-pulse">
            Loading branches...
          </div>
        ) : branches.length === 0 ? (
          <div className="p-2 rounded-xl bg-muted text-[11px] text-muted-foreground italic">
            No branch assigned
          </div>
        ) : (
          <div className="relative">
            <select
              value={activeBranch?.id || ""}
              onChange={(e) => setActiveBranchId(e.target.value)}
              className="w-full pl-7 pr-7 py-1.5 text-xs font-semibold rounded-xl border border-border bg-background focus:outline-none focus:ring-1 focus:ring-primary appearance-none cursor-pointer truncate"
            >
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.city})
                </option>
              ))}
            </select>
            <MapPin className="w-3.5 h-3.5 absolute left-2 top-2 text-primary pointer-events-none" />
            <ChevronDown className="w-3.5 h-3.5 absolute right-2 top-2 text-muted-foreground pointer-events-none" />
          </div>
        )}
      </div>

      {/* Navigation Links */}
      <nav className="flex-1 px-3 space-y-1 overflow-y-auto">
        <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground px-3 py-1">
          Menu ({visibleItems.length})
        </p>
        {visibleItems.map((item) => {
          const isActive = pathname === item.href;
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              prefetch={true}
              onMouseEnter={() => prefetchSectionData(item.href, apiBase, token, activeBranch?.id)}
              onFocus={() => prefetchSectionData(item.href, apiBase, token, activeBranch?.id)}
              onTouchStart={() => prefetchSectionData(item.href, apiBase, token, activeBranch?.id)}
              className={`flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition-all duration-100 active:scale-[0.98] ${
                isActive
                  ? "bg-primary text-primary-foreground font-semibold shadow-sm"
                  : "text-muted-foreground hover:text-foreground hover:bg-muted/70"
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{item.name}</span>
            </Link>
          );
        })}
      </nav>

      {/* Footer Sign Out */}
      <div className="p-3 border-t border-border">
        <button
          onClick={() => logout()}
          className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-all cursor-pointer"
        >
          <LogOut className="w-4 h-4 shrink-0" />
          <span>Sign Out</span>
        </button>
      </div>
    </aside>
  );
}
