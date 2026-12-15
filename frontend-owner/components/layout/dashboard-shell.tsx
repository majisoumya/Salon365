"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { useToast } from "@/components/ui/toast";
import { ConfirmDialog } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { prefetchSectionData } from "@/lib/admin-cache";
import { useAdminTheme } from "@/lib/theme-context";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";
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
  Building2,
  MapPin,
  ChevronDown,
  LogOut,
  Menu,
  X,
  Sparkles,
  Palette,
  Shield,
  Wallet,
  Award,
  MessageCircle,
  BadgePercent,
  Sun,
  Moon,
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
    name: "Branches & Operations",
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
    name: "Services & Pricing",
    href: "/services",
    icon: Scissors,
    permission: "services.manage",
  },
  {
    name: "Staff & Schedules",
    href: "/staff",
    icon: UserCheck,
    permission: "staff.manage",
  },
  {
    name: "Commissions & Perf",
    href: "/commissions",
    icon: BadgePercent,
    permission: "commissions.view",
  },
  {
    name: "Billing & Register",
    href: "/payments",
    icon: CreditCard,
    permission: "payments.read",
  },
  {
    name: "Wallets & Policies",
    href: "/wallets",
    icon: Wallet,
    permission: "wallet.read",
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
    name: "WhatsApp & AI Inbox",
    href: "/inbox",
    icon: MessageCircle,
    permission: "conversations.read",
  },
  {
    name: "Loyalty & Benefits",
    href: "/loyalty",
    icon: Award,
    permission: "marketing.manage",
  },
  {
    name: "Reports & Analytics",
    href: "/reports",
    icon: BarChart3,
    permission: "reports.view",
  },
  {
    name: "AI Business Assistant",
    href: "/assistant",
    icon: Sparkles,
    permission: "reports.view",
  },
  {
    name: "Roles & RBAC",
    href: "/roles",
    icon: ShieldCheck,
    permission: "roles.manage",
  },
  {
    name: "Design System",
    href: "/design-system",
    icon: Palette,
    ownerOnly: true,
  },
];

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, token, logout, hasPermission, isOwner } = useAuth();
  const { branches, activeBranch, setActiveBranchId, isLoadingBranches } = useBranch();
  const { theme, toggleTheme } = useAdminTheme();
  const { showToast } = useToast();
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  const handlePrefetch = useCallback(
    (href: string) => {
      router.prefetch(href);
      prefetchSectionData(href, API_BASE_URL, token, activeBranch?.id);
    },
    [router, token, activeBranch?.id]
  );

  // Pre-warm top operational sections gently after initial dashboard load
  useEffect(() => {
    if (!token || !activeBranch?.id) return;
    const timer = setTimeout(() => {
      ["/appointments", "/customers", "/services", "/staff"].forEach((href) => {
        router.prefetch(href);
        prefetchSectionData(href, API_BASE_URL, token, activeBranch.id);
      });
    }, 900);
    return () => clearTimeout(timer);
  }, [token, activeBranch?.id, router]);

  // Auto close mobile drawer on route change
  useEffect(() => {
    setMobileDrawerOpen(false);
  }, [pathname]);

  if (!user) return null;

  if (!isOwner) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background p-4">
        <div className="max-w-md w-full rounded-2xl border border-rose-200 bg-card p-6 text-center space-y-3 shadow-sm">
          <Shield className="w-8 h-8 text-rose-600 mx-auto" />
          <h2 className="text-base font-bold text-foreground">Owner Portal Access Restricted</h2>
          <p className="text-xs text-muted-foreground">
            Your account ({user.email}) is not authorized for the Owner Portal. Please sign in through your assigned role portal.
          </p>
          <button
            type="button"
            onClick={logout}
            className="px-4 py-2 rounded-xl border border-border text-xs font-semibold hover:bg-muted"
          >
            Sign Out
          </button>
        </div>
      </div>
    );
  }

  // Filter items based on user's granted permissions
  const visibleItems = NAV_ITEMS.filter((item) => {
    if (isOwner) return true;
    if (item.ownerOnly) return false;
    if (!item.permission) return true;
    return hasPermission(item.permission);
  });

  // Calculate user initials
  const initials = user.full_name
    .split(" ")
    .map((n) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const handleBranchChange = (newBranchId: string) => {
    setActiveBranchId(newBranchId);
    const target = branches.find((b) => b.id === newBranchId);
    if (target) {
      showToast(`Active branch context switched to: ${target.name}`, "info");
    }
  };

  const handleConfirmLogout = async () => {
    setIsLoggingOut(true);
    try {
      await logout();
    } finally {
      setIsLoggingOut(false);
      setShowLogoutConfirm(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex flex-col md:flex-row">
      {/* ------------------------------------------------------------- */}
      {/* 1. Desktop Sidebar (hidden on mobile, visible md+)            */}
      {/* ------------------------------------------------------------- */}
      <aside className="hidden md:flex w-64 bg-card border-r border-border flex-col shrink-0 min-h-screen sticky top-0 h-screen">
        {/* Brand Header */}
        <div className="p-4 border-b border-border flex items-center justify-between gap-2">
          <div className="flex items-center space-x-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-primary text-primary-foreground font-black flex items-center justify-center text-sm shadow-sm shadow-primary/30 shrink-0">
              S360
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-bold leading-tight text-foreground truncate">Salon360</h2>
              <p className="text-[10px] text-muted-foreground uppercase tracking-wider font-semibold truncate">
                Multi-Branch Suite
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            title={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            aria-label={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            className="p-2 rounded-xl border border-border bg-secondary/70 hover:bg-secondary text-foreground transition-colors shrink-0"
          >
            {theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-foreground" />}
          </button>
        </div>

        {/* User Info Capsule */}
        <div className="p-3 mx-3 my-2.5 rounded-xl bg-muted/60 border border-border/60 flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-primary/10 text-primary font-bold text-xs flex items-center justify-center shrink-0">
            {initials}
          </div>
          <div className="overflow-hidden flex-1">
            <p className="text-xs font-semibold truncate text-foreground">{user.full_name}</p>
            <p className="text-[10px] text-muted-foreground truncate">{user.email}</p>
            <div className="mt-1 flex items-center gap-1.5">
              <span className="px-2 py-0.5 rounded-full text-[9px] font-bold uppercase tracking-wider bg-primary/10 text-primary">
                {user.roles[0]?.role || "Staff"}
              </span>
              <span className="text-[9px] text-muted-foreground truncate">
                {user.roles[0]?.branch_id ? "Branch Scoped" : "Org-Wide"}
              </span>
            </div>
          </div>
        </div>

        {/* Active Branch Selector */}
        <div className="px-3 pb-2">
          <div className="flex items-center justify-between px-1 mb-1">
            <label className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground block">
              Active Branch Context
            </label>
            <span className="text-[9px] text-emerald-600 dark:text-emerald-400 font-medium flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
              Live Scope
            </span>
          </div>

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
                onChange={(e) => handleBranchChange(e.target.value)}
                className="w-full pl-7 pr-7 py-1.5 text-xs font-semibold rounded-xl border border-input bg-background focus:outline-none focus:ring-1 focus:ring-primary appearance-none cursor-pointer truncate"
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
                onMouseEnter={() => handlePrefetch(item.href)}
                onFocus={() => handlePrefetch(item.href)}
                className={cn(
                  "flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition-all",
                  isActive
                    ? "bg-primary text-primary-foreground font-semibold shadow-sm"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted/70"
                )}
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
            onClick={() => setShowLogoutConfirm(true)}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-all cursor-pointer"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            <span>Sign Out Session</span>
          </button>
        </div>
      </aside>

      {/* ------------------------------------------------------------- */}
      {/* 2. Mobile Header (visible only on screens < md)               */}
      {/* ------------------------------------------------------------- */}
      <header className="md:hidden sticky top-0 z-40 bg-card/95 backdrop-blur-xs border-b border-border px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <button
            onClick={() => setMobileDrawerOpen(true)}
            className="p-1.5 rounded-xl border border-border text-foreground hover:bg-muted"
            aria-label="Open mobile menu"
          >
            <Menu className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-primary text-primary-foreground font-black text-xs flex items-center justify-center">
              S360
            </div>
            <span className="font-bold text-sm">Salon360</span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {activeBranch && (
            <span className="text-[11px] font-semibold text-muted-foreground bg-muted px-2.5 py-1 rounded-full truncate max-w-[120px]">
              {activeBranch.name}
            </span>
          )}
          <button
            type="button"
            onClick={toggleTheme}
            title={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            aria-label={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            className="p-1.5 rounded-lg border border-border bg-secondary/70 text-foreground hover:bg-secondary transition-colors"
          >
            {theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
          </button>
          <button
            onClick={() => setShowLogoutConfirm(true)}
            className="p-1.5 rounded-lg text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
            aria-label="Sign out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* ------------------------------------------------------------- */}
      {/* 3. Mobile Slide-Over Drawer Navigation                        */}
      {/* ------------------------------------------------------------- */}
      {mobileDrawerOpen && (
        <div className="md:hidden fixed inset-0 z-50 flex">
          {/* Backdrop */}
          <div
            className="fixed inset-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in"
            onClick={() => setMobileDrawerOpen(false)}
          />

          {/* Drawer content */}
          <div className="relative z-50 w-72 bg-card h-full flex flex-col p-4 shadow-elevation space-y-4 animate-in slide-in-from-left duration-200">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-primary text-primary-foreground font-black text-xs flex items-center justify-center">
                  S360
                </div>
                <div>
                  <h3 className="font-bold text-sm">Salon360</h3>
                  <p className="text-[10px] text-muted-foreground">{user.full_name}</p>
                </div>
              </div>
              <button
                onClick={() => setMobileDrawerOpen(false)}
                className="p-1.5 rounded-xl border border-border text-muted-foreground hover:text-foreground"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Branch Switcher in Mobile Drawer */}
            <div className="space-y-1">
              <label className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground px-1">
                Branch Context
              </label>
              <select
                value={activeBranch?.id || ""}
                onChange={(e) => handleBranchChange(e.target.value)}
                className="w-full px-2.5 py-1.5 text-xs font-semibold rounded-xl border border-input bg-background"
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.city})
                  </option>
                ))}
              </select>
            </div>

            {/* Nav list */}
            <nav className="flex-1 space-y-1 overflow-y-auto">
              {visibleItems.map((item) => {
                const isActive = pathname === item.href;
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition-all",
                      isActive
                        ? "bg-primary text-primary-foreground font-semibold shadow-sm"
                        : "text-muted-foreground hover:text-foreground hover:bg-muted/70"
                    )}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span>{item.name}</span>
                  </Link>
                );
              })}
            </nav>

            <div className="pt-2 border-t border-border">
              <button
                onClick={() => setShowLogoutConfirm(true)}
                className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
              >
                <LogOut className="w-4 h-4 shrink-0" />
                <span>Sign Out</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------- */}
      {/* 4. Main Scrollable Content Area                               */}
      {/* ------------------------------------------------------------- */}
      <main className="flex-1 p-4 md:p-8 max-w-7xl w-full mx-auto overflow-y-auto pb-20 md:pb-8">
        {children}
      </main>

      {/* ------------------------------------------------------------- */}
      {/* 5. Mobile Bottom Tab Bar (Quick thumb actions on mobile)      */}
      {/* ------------------------------------------------------------- */}
      <nav className="md:hidden fixed bottom-0 left-0 right-0 z-40 bg-card/95 backdrop-blur-md border-t border-border px-3 py-2 flex items-center justify-around shadow-elevation">
        <Link
          href="/dashboard"
          className={cn(
            "flex flex-col items-center gap-1 text-[10px] font-medium transition-colors",
            pathname === "/dashboard" ? "text-primary font-bold" : "text-muted-foreground"
          )}
        >
          <LayoutDashboard className="w-4 h-4" />
          <span>Home</span>
        </Link>
        <Link
          href="/appointments"
          className={cn(
            "flex flex-col items-center gap-1 text-[10px] font-medium transition-colors",
            pathname === "/appointments" ? "text-primary font-bold" : "text-muted-foreground"
          )}
        >
          <Calendar className="w-4 h-4" />
          <span>Calendar</span>
        </Link>
        <Link
          href="/customers"
          className={cn(
            "flex flex-col items-center gap-1 text-[10px] font-medium transition-colors",
            pathname === "/customers" ? "text-primary font-bold" : "text-muted-foreground"
          )}
        >
          <Users className="w-4 h-4" />
          <span>Clients</span>
        </Link>
        <Link
          href="/branches"
          className={cn(
            "flex flex-col items-center gap-1 text-[10px] font-medium transition-colors",
            pathname === "/branches" ? "text-primary font-bold" : "text-muted-foreground"
          )}
        >
          <Building2 className="w-4 h-4" />
          <span>Branches</span>
        </Link>
        <button
          onClick={() => setMobileDrawerOpen(true)}
          className="flex flex-col items-center gap-1 text-[10px] font-medium text-muted-foreground"
        >
          <Menu className="w-4 h-4" />
          <span>More</span>
        </button>
      </nav>

      {/* Confirmation Dialog for Logout */}
      <ConfirmDialog
        isOpen={showLogoutConfirm}
        onClose={() => setShowLogoutConfirm(false)}
        onConfirm={handleConfirmLogout}
        isLoading={isLoggingOut}
        title="Sign Out of Salon360?"
        description="Are you sure you want to end your authenticated session? You will be returned to the login screen."
        confirmText="Sign Out"
        variant="destructive"
      />
    </div>
  );
}
