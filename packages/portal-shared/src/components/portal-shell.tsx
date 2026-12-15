"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BadgePercent,
  BarChart3,
  Building2,
  Calendar,
  ChevronDown,
  CreditCard,
  LayoutDashboard,
  LogOut,
  MapPin,
  Megaphone,
  Menu,
  MessageCircle,
  Moon,
  Package,
  Scissors,
  ShieldCheck,
  Sun,
  UserCheck,
  Users,
  Wallet,
  X,
} from "lucide-react";
import { usePortalAuth } from "./portal-auth-provider";
import { usePortalTheme } from "./portal-theme-provider";
import { NavItemConfig } from "../types/auth";
import { cn, PortalButton } from "./ui";

const ROUTE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  "/dashboard": LayoutDashboard,
  "/desk": LayoutDashboard,
  "/schedule": LayoutDashboard,
  "/appointments": Calendar,
  "/customers": Users,
  "/services": Scissors,
  "/staff": UserCheck,
  "/team-access": ShieldCheck,
  "/commissions": BadgePercent,
  "/payments": CreditCard,
  "/wallets": Wallet,
  "/inventory": Package,
  "/marketing": Megaphone,
  "/inbox": MessageCircle,
  "/reports": BarChart3,
  "/settings": Building2,
};

function getRouteIcon(href: string) {
  return ROUTE_ICONS[href] || LayoutDashboard;
}

export function PortalShell({
  portalTitle,
  portalBadge,
  navItems,
  children,
}: {
  portalTitle: string;
  portalBadge: string;
  navItems: NavItemConfig[];
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, branches, activeBranch, setActiveBranchId, isLoading, hasAccess, hasPermission, logout } =
    usePortalAuth();
  const { theme, toggleTheme } = usePortalTheme();

  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  useEffect(() => {
    if (!isLoading && !user) {
      router.replace("/login");
    }
  }, [isLoading, user, router]);

  const visibleNav = useMemo(
    () =>
      navItems.filter(
        (item) => !item.permission || hasPermission(item.permission, activeBranch?.id)
      ),
    [navItems, hasPermission, activeBranch?.id]
  );

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="text-center space-y-2">
          <div className="w-9 h-9 rounded-xl bg-primary text-primary-foreground font-black flex items-center justify-center text-sm mx-auto animate-pulse">
            S360
          </div>
          <p className="text-xs font-medium text-muted-foreground">Loading workspace...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <p className="text-sm font-medium text-muted-foreground">Redirecting to sign in...</p>
      </div>
    );
  }

  if (!hasAccess) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background p-4">
        <div className="max-w-md w-full rounded-2xl border border-border bg-card p-6 text-center space-y-3 shadow-card">
          <h1 className="text-lg font-bold text-foreground">Access Denied</h1>
          <p className="text-xs text-muted-foreground">
            Your account does not have access to {portalTitle}.
          </p>
          <PortalButton onClick={() => logout()} variant="primary">
            Sign Out
          </PortalButton>
        </div>
      </div>
    );
  }

  const initials = (user.full_name || "S3")
    .split(" ")
    .map((n) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const roleLabel = user.roles[0]?.role ? user.roles[0].role.replace(/_/g, " ") : portalBadge;
  const mobileQuickItems = visibleNav.slice(0, 4);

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
      {/* 1. Desktop Sidebar (hidden on mobile, visible md+) */}
      <aside className="hidden md:flex w-64 bg-card border-r border-border flex-col shrink-0 min-h-screen sticky top-0 h-screen">
        {/* Brand Header + Theme Toggle */}
        <div className="p-4 border-b border-border flex items-center justify-between gap-2">
          <div className="flex items-center space-x-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-primary text-primary-foreground font-black flex items-center justify-center text-sm shadow-sm shadow-primary/30 shrink-0">
              S360
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-bold leading-tight text-foreground truncate">Salon360</h2>
              <p className="text-[10px] text-muted-foreground uppercase tracking-wider font-semibold truncate">
                {portalBadge}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            title={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            aria-label={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            className="p-2 rounded-xl border border-border bg-secondary/70 hover:bg-secondary text-foreground transition-colors shrink-0 cursor-pointer"
          >
            {theme === "dark" ? (
              <Sun className="w-4 h-4 text-amber-400" />
            ) : (
              <Moon className="w-4 h-4 text-foreground" />
            )}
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
                {roleLabel}
              </span>
              <span className="text-[9px] text-muted-foreground truncate">
                {activeBranch ? activeBranch.code : "Branch Scoped"}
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

          {branches.length === 0 ? (
            <div className="p-2 rounded-xl bg-muted text-[11px] text-muted-foreground italic">
              No branch assigned
            </div>
          ) : branches.length === 1 ? (
            <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-xl border border-input bg-background text-xs font-semibold text-foreground">
              <MapPin className="w-3.5 h-3.5 text-primary shrink-0" />
              <span className="truncate">
                {branches[0].name} ({branches[0].city})
              </span>
            </div>
          ) : (
            <div className="relative">
              <select
                value={activeBranch?.id || ""}
                onChange={(e) => setActiveBranchId(e.target.value)}
                className="w-full pl-7 pr-7 py-1.5 text-xs font-semibold rounded-xl border border-input bg-background text-foreground focus:outline-none focus:ring-1 focus:ring-primary appearance-none cursor-pointer truncate"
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
            Menu ({visibleNav.length})
          </p>
          {visibleNav.map((item) => {
            const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
            const Icon = getRouteIcon(item.href);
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
                <span className="truncate">{item.name}</span>
              </Link>
            );
          })}
        </nav>

        {/* Footer Sign Out */}
        <div className="p-3 border-t border-border">
          <button
            type="button"
            onClick={() => setShowLogoutConfirm(true)}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-all cursor-pointer"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            <span>Sign Out Session</span>
          </button>
        </div>
      </aside>

      {/* 2. Mobile Header (visible only on screens < md) */}
      <header className="md:hidden sticky top-0 z-40 bg-card/95 backdrop-blur-sm border-b border-border px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setMobileDrawerOpen(true)}
            className="p-1.5 rounded-xl border border-border text-foreground hover:bg-muted cursor-pointer"
            aria-label="Open mobile menu"
          >
            <Menu className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-primary text-primary-foreground font-black text-xs flex items-center justify-center">
              S360
            </div>
            <span className="font-bold text-sm text-foreground">Salon360</span>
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
            className="p-1.5 rounded-lg border border-border bg-secondary/70 text-foreground hover:bg-secondary transition-colors cursor-pointer"
          >
            {theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={() => setShowLogoutConfirm(true)}
            className="p-1.5 rounded-lg text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer"
            aria-label="Sign out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* 3. Mobile Slide-Over Drawer Navigation */}
      {mobileDrawerOpen && (
        <div className="md:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-black/50 backdrop-blur-sm transition-opacity"
            onClick={() => setMobileDrawerOpen(false)}
          />

          <div className="relative z-50 w-72 bg-card h-full flex flex-col p-4 shadow-elevation space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-primary text-primary-foreground font-black text-xs flex items-center justify-center">
                  S360
                </div>
                <div>
                  <h3 className="font-bold text-sm text-foreground">Salon360</h3>
                  <p className="text-[10px] text-muted-foreground">{user.full_name}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(false)}
                className="p-1.5 rounded-xl border border-border text-muted-foreground hover:text-foreground cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {branches.length > 0 && (
              <div className="space-y-1">
                <label className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground px-1">
                  Branch Context
                </label>
                {branches.length === 1 ? (
                  <div className="px-2.5 py-1.5 text-xs font-semibold rounded-xl border border-input bg-background text-foreground">
                    {branches[0].name} ({branches[0].city})
                  </div>
                ) : (
                  <select
                    value={activeBranch?.id || ""}
                    onChange={(e) => setActiveBranchId(e.target.value)}
                    className="w-full px-2.5 py-1.5 text-xs font-semibold rounded-xl border border-input bg-background text-foreground"
                  >
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name} ({b.city})
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )}

            <nav className="flex-1 space-y-1 overflow-y-auto">
              {visibleNav.map((item) => {
                const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
                const Icon = getRouteIcon(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileDrawerOpen(false)}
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
                type="button"
                onClick={() => setShowLogoutConfirm(true)}
                className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer"
              >
                <LogOut className="w-4 h-4 shrink-0" />
                <span>Sign Out</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 4. Main Scrollable Content Area */}
      <main className="flex-1 p-4 md:p-8 max-w-7xl w-full mx-auto overflow-y-auto pb-20 md:pb-8">
        <div className="portal-fade-in">{children}</div>
      </main>

      {/* 5. Mobile Bottom Tab Bar */}
      <nav className="md:hidden fixed bottom-0 left-0 right-0 z-40 bg-card/95 backdrop-blur-md border-t border-border px-3 py-2 flex items-center justify-around shadow-elevation">
        {mobileQuickItems.map((item) => {
          const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
          const Icon = getRouteIcon(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex flex-col items-center gap-1 text-[10px] font-medium transition-colors",
                isActive ? "text-primary font-bold" : "text-muted-foreground"
              )}
            >
              <Icon className="w-4 h-4" />
              <span className="truncate max-w-[64px]">{item.name.split(" ")[0]}</span>
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => setMobileDrawerOpen(true)}
          className="flex flex-col items-center gap-1 text-[10px] font-medium text-muted-foreground cursor-pointer"
        >
          <Menu className="w-4 h-4" />
          <span>More</span>
        </button>
      </nav>

      {/* Logout Confirmation Modal */}
      {showLogoutConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4">
          <div className="w-full max-w-sm rounded-2xl border border-border bg-card p-6 shadow-elevation space-y-4">
            <div className="space-y-1">
              <h3 className="text-base font-bold text-foreground">Sign Out of Salon360?</h3>
              <p className="text-xs text-muted-foreground">
                Are you sure you want to end your authenticated session? You will be returned to the login screen.
              </p>
            </div>
            <div className="flex items-center justify-end gap-2">
              <PortalButton
                variant="outline"
                onClick={() => setShowLogoutConfirm(false)}
                disabled={isLoggingOut}
              >
                Cancel
              </PortalButton>
              <PortalButton
                variant="primary"
                onClick={handleConfirmLogout}
                disabled={isLoggingOut}
                className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              >
                {isLoggingOut ? "Signing out..." : "Sign Out"}
              </PortalButton>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
