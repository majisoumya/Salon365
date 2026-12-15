"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalPageHeader,
  PortalSkeletonCard,
  PortalStatCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Calendar,
  CheckCircle2,
  Clock,
  CreditCard,
  Lock,
  MapPin,
  RefreshCw,
  ShieldAlert,
  Users,
  Wallet,
} from "lucide-react";

interface DashboardSummaryData {
  organization_name: string;
  active_branch_id?: string;
  active_branch_name?: string;
  active_branch_city?: string;
  active_branch_timezone?: string;
  active_branch_is_open_today: boolean;
  active_branch_today_hours?: string;
  active_staff_count: number;
  scheduled_closures_count: number;
  active_services_count?: number;
  total_customers_count?: number;
}

interface OverviewSnapshot {
  boundary: {
    from_date: string;
    to_date: string;
    timezone: string;
    branch_scope_label: string;
  };
  revenue: {
    active_booked_revenue: string | number;
    recognized_revenue: string | number;
    gross_collected_payments: string | number;
    refunds_processed: string | number;
    net_cash_collections: string | number;
    completed_unpaid_balance_due: string | number;
    upcoming_balance_due: string | number;
    advance_collected: string | number;
  };
  appointments: {
    total_valid_bookings: number;
    confirmed_count: number;
    checked_in_count: number;
    in_service_count: number;
    completed_count: number;
    cancelled_count: number;
    no_show_count: number;
    pending_payment_count: number;
    completion_rate_pct: number;
  };
}

interface WalletLiabilitySnapshot {
  total_outstanding_liability: string | number;
  funded_wallets_count: number;
  expiring_30d_amount: string | number;
}

interface AppointmentPreview {
  id: string;
  booking_reference?: string;
  customer_name?: string;
  service_name?: string;
  staff_name?: string;
  scheduled_start_at?: string;
  status: string;
}

function fmtInr(v: string | number | null | undefined): string {
  const num = Number(v ?? 0);
  if (Number.isNaN(num)) return "₹0.00";
  return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function localDateISO(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function BranchManagerDashboardPage() {
  const { user, branches, activeBranch, hasPermission, apiFetch } = usePortalAuth();

  const [windowMode, setWindowMode] = useState<"today" | "30d">("30d");
  const [summary, setSummary] = useState<DashboardSummaryData | null>(null);
  const [overview, setOverview] = useState<OverviewSnapshot | null>(null);
  const [walletSnap, setWalletSnap] = useState<WalletLiabilitySnapshot | null>(null);
  const [appointments, setAppointments] = useState<AppointmentPreview[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const branchId = activeBranch?.id;
  const canViewReports = hasPermission("reports.view", branchId);
  const canViewFinance = hasPermission("reports.finance", branchId);
  const canReadAppointments = hasPermission("appointments.read", branchId);
  const canReadWallets = hasPermission("wallet.read", branchId);

  const fetchDashboard = useCallback(async () => {
    if (!branchId) {
      setIsLoading(false);
      return;
    }

    setIsLoading(true);
    setErrorMsg(null);
    try {
      const now = new Date();
      const toStr = localDateISO(now);
      const fromDate = new Date(now);
      if (windowMode === "30d") {
        fromDate.setDate(fromDate.getDate() - 29);
      }
      const fromStr = localDateISO(fromDate);

      const repParams = new URLSearchParams({
        from_date: fromStr,
        to_date: toStr,
        branch_id: branchId,
      });

      const [sumRes, ovRes, walRes, apptRes] = await Promise.all([
        apiFetch(`/dashboard/summary?branch_id=${branchId}`),
        canViewReports ? apiFetch(`/reports/overview?${repParams.toString()}`) : Promise.resolve(null),
        canViewFinance ? apiFetch(`/reports/wallet-liability?${repParams.toString()}`) : Promise.resolve(null),
        canReadAppointments ? apiFetch(`/appointments?branch_id=${branchId}&limit=5`) : Promise.resolve(null),
      ]);

      if (!sumRes.ok) {
        const err = await sumRes.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || `Dashboard summary failed (${sumRes.status}).`);
      }

      setSummary(await sumRes.json());
      setOverview(ovRes && ovRes.ok ? await ovRes.json() : null);
      setWalletSnap(walRes && walRes.ok ? await walRes.json() : null);

      if (apptRes && apptRes.ok) {
        const apptPayload = await apptRes.json();
        const items = Array.isArray(apptPayload) ? apptPayload : apptPayload?.items || [];
        setAppointments(items.slice(0, 5));
      } else {
        setAppointments([]);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load branch dashboard.");
    } finally {
      setIsLoading(false);
    }
  }, [branchId, windowMode, canViewReports, canViewFinance, canReadAppointments, apiFetch]);

  useEffect(() => {
    fetchDashboard();
  }, [fetchDashboard]);

  if (!user) return null;

  if (branches.length === 0 || !activeBranch) {
    return (
      <PortalCard className="p-8 text-center space-y-3">
        <ShieldAlert className="w-8 h-8 text-amber-600 mx-auto" />
        <h2 className="text-base font-bold text-slate-900">No Branch Assigned</h2>
        <p className="text-xs text-slate-500 max-w-md mx-auto">
          Your Branch Manager account ({user.email}) is not assigned to an active branch yet. Contact your Salon Owner.
        </p>
      </PortalCard>
    );
  }

  const quickModules = [
    { name: "Appointments", href: "/appointments", perm: "appointments.read", desc: "Manage branch bookings & walk-ins" },
    { name: "Staff & Schedules", href: "/staff", perm: "staff.manage", desc: "Stylist shifts, breaks & availability" },
    { name: "Staff Logins", href: "/team-access", perm: "users.manage", desc: "Create Receptionist & Stylist logins" },
    { name: "Billing & Register", href: "/payments", perm: "payments.read", desc: "POS payments, deposits & refunds" },
    { name: "Inventory", href: "/inventory", perm: "inventory.manage", desc: "Branch stock levels & alerts" },
    { name: "Branch Settings", href: "/settings", perm: "settings.manage", desc: "Hours, holidays & local policies" },
  ].filter((m) => hasPermission(m.perm, branchId));

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title={`${activeBranch.name} Overview`}
        description={`Signed in as ${user.full_name} (${user.email})${activeBranch.city ? ` · ${activeBranch.city}` : ""}`}
        badge={
          <div className="flex items-center gap-1.5">
            <PortalBadge variant="success" hasDot>
              Branch Manager
            </PortalBadge>
            <PortalBadge variant="neutral">{activeBranch.code}</PortalBadge>
          </div>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-border p-0.5 bg-muted/40">
              <button
                type="button"
                onClick={() => setWindowMode("today")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                  windowMode === "today"
                    ? "bg-card text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Today
              </button>
              <button
                type="button"
                onClick={() => setWindowMode("30d")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                  windowMode === "30d"
                    ? "bg-card text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Last 30 Days
              </button>
            </div>
            <PortalButton variant="outline" onClick={fetchDashboard} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
          </div>
        }
      />

      {/* Error State */}
      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-800 font-medium">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={fetchDashboard}>
            Retry
          </PortalButton>
        </PortalCard>
      )}

      {/* Loading Skeleton */}
      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : (
        <>
          {/* Branch Operational Status Card */}
          <PortalCard className="p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <div className="p-2.5 rounded-xl bg-primary/10 text-primary shrink-0">
                <MapPin className="w-5 h-5" />
              </div>
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <h2 className="text-sm font-bold text-foreground">
                    {summary?.active_branch_name || activeBranch.name}
                  </h2>
                  <PortalBadge variant={summary?.active_branch_is_open_today ? "success" : "warning"}>
                    {summary?.active_branch_is_open_today ? "Open Today" : "Closed Today"}
                  </PortalBadge>
                </div>
                <p className="text-xs text-muted-foreground">
                  Hours:{" "}
                  <span className="font-medium text-foreground">
                    {summary?.active_branch_today_hours || "Configured in Branch Settings"}
                  </span>
                  {summary?.active_branch_timezone ? ` (${summary.active_branch_timezone})` : ""}
                </p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-4 sm:gap-6 text-xs">
              <div>
                <p className="text-[11px] text-muted-foreground font-medium">Active Staff</p>
                <p className="text-base font-bold text-foreground">{summary?.active_staff_count ?? 0}</p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground font-medium">Active Services</p>
                <p className="text-base font-bold text-foreground">{summary?.active_services_count ?? 0}</p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground font-medium">Closures</p>
                <p className="text-base font-bold text-foreground">{summary?.scheduled_closures_count ?? 0}</p>
              </div>
            </div>
          </PortalCard>

          {/* Permission-Gated Operational & Financial KPIs */}
          {!canViewReports && !canViewFinance ? (
            <PortalCard className="p-6 flex items-center gap-3 border-amber-200 bg-amber-50/50">
              <Lock className="w-5 h-5 text-amber-600 shrink-0" />
              <div className="text-xs">
                <p className="font-bold text-foreground">KPI Summaries Restricted</p>
                <p className="text-muted-foreground">
                  Your account does not currently have <code>reports.view</code> or <code>reports.finance</code> permissions for this branch.
                </p>
              </div>
            </PortalCard>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {canViewFinance && overview && (
                <>
                  <PortalStatCard
                    title="Recognized Revenue"
                    value={fmtInr(overview.revenue.recognized_revenue)}
                    change={`${overview.appointments.completed_count} completed`}
                    trend="up"
                    period={`Booked: ${fmtInr(overview.revenue.active_booked_revenue)}`}
                    icon={<BarChart3 className="w-4 h-4" />}
                  />
                  <PortalStatCard
                    title="Net Cash Collections"
                    value={fmtInr(overview.revenue.net_cash_collections)}
                    change={`Advance: ${fmtInr(overview.revenue.advance_collected)}`}
                    trend="up"
                    period={`Refunds: ${fmtInr(overview.revenue.refunds_processed)}`}
                    icon={<CreditCard className="w-4 h-4" />}
                  />
                </>
              )}

              {canViewReports && overview && (
                <>
                  <PortalStatCard
                    title="Branch Bookings"
                    value={overview.appointments.total_valid_bookings}
                    change={`Confirmed: ${overview.appointments.confirmed_count}`}
                    trend="neutral"
                    period={`Completed: ${overview.appointments.completed_count}`}
                    icon={<Calendar className="w-4 h-4" />}
                  />
                  <PortalStatCard
                    title="Completion Rate"
                    value={`${overview.appointments.completion_rate_pct}%`}
                    change={`In Service: ${overview.appointments.in_service_count}`}
                    trend="up"
                    period={`No-Show: ${overview.appointments.no_show_count}`}
                    icon={<CheckCircle2 className="w-4 h-4" />}
                  />
                </>
              )}
            </div>
          )}

          {/* Wallet Liability Card (finance + wallet permission) */}
          {canViewFinance && canReadWallets && walletSnap && (
            <PortalCard className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="p-2.5 rounded-xl bg-amber-50 text-amber-700">
                  <Wallet className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    Branch Wallet Liability
                  </h3>
                  <p className="text-[11px] text-slate-500">
                    {walletSnap.funded_wallets_count} funded customer wallets · Expiring in 30d:{" "}
                    {fmtInr(walletSnap.expiring_30d_amount)}
                  </p>
                </div>
              </div>
              <p className="text-lg font-bold text-slate-900">
                {fmtInr(walletSnap.total_outstanding_liability)}
              </p>
            </PortalCard>
          )}

          {/* Two-column Operational Detail: Recent Branch Appointments + Quick Actions */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {canReadAppointments ? (
              <PortalCard className="lg:col-span-2 p-5 space-y-4">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div className="flex items-center gap-2">
                    <Clock className="w-4 h-4 text-primary" />
                    <h2 className="text-sm font-bold text-foreground">Recent Branch Appointments</h2>
                  </div>
                  <Link href="/appointments" className="text-xs font-semibold text-primary hover:underline flex items-center gap-1">
                    Open Schedule <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                </div>

                {appointments.length === 0 ? (
                  <p className="text-xs text-muted-foreground py-6 text-center">
                    No appointments found for {activeBranch.name} yet.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {appointments.map((appt) => (
                      <div
                        key={appt.id}
                        className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-xl border border-border bg-muted/40 hover:bg-muted/70 hover:border-primary/30 transition-all text-xs"
                      >
                        <div className="space-y-0.5">
                          <p className="font-bold text-foreground">
                            {appt.customer_name || "Customer"}{" "}
                            {appt.booking_reference ? (
                              <span className="font-mono text-[11px] text-muted-foreground">
                                ({appt.booking_reference})
                              </span>
                            ) : null}
                          </p>
                          <p className="text-[11px] text-muted-foreground">
                            {appt.service_name || "Service"}
                            {appt.staff_name ? ` · Stylist: ${appt.staff_name}` : ""}
                          </p>
                        </div>
                        <PortalBadge variant={appt.status === "completed" ? "success" : "primary"}>
                          {appt.status.replace("_", " ")}
                        </PortalBadge>
                      </div>
                    ))}
                  </div>
                )}
              </PortalCard>
            ) : (
              <PortalCard className="lg:col-span-2 p-6 flex items-center gap-3">
                <Lock className="w-5 h-5 text-muted-foreground" />
                <p className="text-xs text-muted-foreground">
                  Appointment schedule preview requires <code>appointments.read</code> permission.
                </p>
              </PortalCard>
            )}

            {/* Quick Permitted Modules */}
            <PortalCard className="p-5 space-y-3">
              <div className="flex items-center gap-2 border-b border-border pb-2.5">
                <Users className="w-4 h-4 text-primary" />
                <h2 className="text-sm font-bold text-foreground">Branch Modules</h2>
              </div>
              {quickModules.length === 0 ? (
                <p className="text-xs text-muted-foreground">No module permissions granted.</p>
              ) : (
                <div className="space-y-2">
                  {quickModules.map((mod) => (
                    <Link
                      key={mod.href}
                      href={mod.href}
                      className="group flex items-center justify-between p-3 rounded-xl border border-border hover:border-primary/40 hover:bg-accent/40 hover:-translate-y-0.5 transition-all duration-200"
                    >
                      <div>
                        <p className="text-xs font-bold text-foreground group-hover:text-primary transition-colors">
                          {mod.name}
                        </p>
                        <p className="text-[11px] text-muted-foreground">{mod.desc}</p>
                      </div>
                      <ArrowRight className="w-3.5 h-3.5 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0" />
                    </Link>
                  ))}
                </div>
              )}
            </PortalCard>
          </div>
        </>
      )}
    </div>
  );
}
