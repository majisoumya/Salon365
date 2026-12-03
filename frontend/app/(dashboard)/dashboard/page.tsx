"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorPanel } from "@/components/ui/error-panel";
import { StatCard } from "@/components/ui/stat-card";
import { SkeletonCard } from "@/components/ui/skeleton";
import {
  Building2,
  Users,
  ShieldCheck,
  Clock,
  ArrowRight,
  Calendar,
  CreditCard,
  BarChart3,
  MapPin,
  Lock,
  CheckCircle2,
  Wallet,
  AlertTriangle,
} from "lucide-react";

interface DashboardSummaryData {
  organization_name: string;
  organization_id: string;
  active_branch_id?: string;
  active_branch_name?: string;
  active_branch_city?: string;
  active_branch_timezone?: string;
  active_branch_is_open_today: boolean;
  active_branch_today_hours?: string;
  total_branches_count: number;
  active_staff_count: number;
  scheduled_closures_count: number;
  audit_events_count: number;
  active_services_count?: number;
  categories_count?: number;
  total_customers_count?: number;
  modules: {
    name: string;
    path: string;
    status: "live" | "scheduled";
    step: string;
    description: string;
  }[];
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
    wallet_applied_completed: string | number;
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

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

function fmtInr(v: string | number | null | undefined): string {
  const num = Number(v ?? 0);
  if (Number.isNaN(num)) return "₹0.00";
  return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function localDateISO(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(
    d.getDate()
  ).padStart(2, "0")}`;
}

export default function DashboardOverviewPage() {
  const { user, token, hasPermission } = useAuth();
  const { activeBranch } = useBranch();
  const [summary, setSummary] = useState<DashboardSummaryData | null>(null);
  const [overview, setOverview] = useState<OverviewSnapshot | null>(null);
  const [walletSnap, setWalletSnap] = useState<WalletLiabilitySnapshot | null>(null);
  const [windowMode, setWindowMode] = useState<"today" | "30d">("30d");
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canViewReports = hasPermission("reports.view", activeBranch?.id);
  const canViewFinance = hasPermission("reports.finance", activeBranch?.id);

  const fetchDashboard = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    setErrorMsg(null);
    const headers: Record<string, string> = {
      Authorization: `Bearer ${token}`,
      ...(activeBranch?.id ? { "X-Branch-ID": activeBranch.id } : {}),
    };

    try {
      const branchParam = activeBranch?.id ? `?branch_id=${activeBranch.id}` : "";
      const summaryPromise = fetch(`${API_BASE_URL}/dashboard/summary${branchParam}`, { headers });

      const now = new Date();
      const toStr = localDateISO(now);
      const fromDate = new Date(now);
      if (windowMode === "30d") {
        fromDate.setDate(fromDate.getDate() - 29);
      }
      const fromStr = localDateISO(fromDate);
      const repParams = new URLSearchParams({ from_date: fromStr, to_date: toStr });
      if (activeBranch?.id) repParams.set("branch_id", activeBranch.id);

      const overviewPromise = canViewReports
        ? fetch(`${API_BASE_URL}/reports/overview?${repParams.toString()}`, { headers })
        : Promise.resolve(null);
      const walletPromise = canViewFinance
        ? fetch(`${API_BASE_URL}/reports/wallet-liability?${repParams.toString()}`, { headers })
        : Promise.resolve(null);

      const [sumRes, ovRes, walRes] = await Promise.all([
        summaryPromise,
        overviewPromise,
        walletPromise,
      ]);

      if (!sumRes.ok) {
        throw new Error(`Dashboard summary returned status ${sumRes.status}.`);
      }
      setSummary(await sumRes.json());
      setOverview(ovRes && ovRes.ok ? await ovRes.json() : null);
      setWalletSnap(walRes && walRes.ok ? await walRes.json() : null);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load dashboard overview.");
    } finally {
      setIsLoading(false);
    }
  }, [token, activeBranch?.id, windowMode, canViewReports, canViewFinance]);

  useEffect(() => {
    fetchDashboard();
  }, [fetchDashboard]);

  if (!user) return null;

  return (
    <div className="space-y-8">
      {/* Page Header */}
      <PageHeader
        title={`${summary?.organization_name || "Salon360"} Operations`}
        description={`Authenticated session active for ${user.full_name} (${user.email}).`}
        badge={
          <Badge variant="success" hasDot>
            Live Production DB
          </Badge>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canViewReports && (
              <Link href="/reports">
                <Button variant="primary" size="sm" leftIcon={<BarChart3 className="w-3.5 h-3.5" />}>
                  Full Analytics &amp; Reports
                </Button>
              </Link>
            )}
            <Link href="/branches">
              <Button variant="outline" size="sm" leftIcon={<Building2 className="w-3.5 h-3.5" />}>
                Manage Branches
              </Button>
            </Link>
          </div>
        }
      />

      {/* Production Integrity Banner */}
      <div className="p-4 rounded-2xl bg-card border border-border flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-subtle">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-primary/10 text-primary flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-xs font-bold text-foreground">
              Authentic Multi-Branch Operational &amp; Financial Context
            </h3>
            <p className="text-[11px] text-muted-foreground leading-relaxed">
              Every figure reflects actual PostgreSQL rows with booked pipeline, recognized
              completed revenue, net cash collections, and unpaid receivables cleanly separated.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {canViewReports && (
            <div className="inline-flex rounded-lg border border-border p-0.5 bg-muted/40">
              <button
                type="button"
                onClick={() => setWindowMode("today")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                  windowMode === "today"
                    ? "bg-card text-foreground shadow-sm"
                    : "text-muted-foreground"
                }`}
              >
                Today
              </button>
              <button
                type="button"
                onClick={() => setWindowMode("30d")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                  windowMode === "30d"
                    ? "bg-card text-foreground shadow-sm"
                    : "text-muted-foreground"
                }`}
              >
                Last 30 Days
              </button>
            </div>
          )}
          <span className="text-[11px] font-mono text-muted-foreground px-2.5 py-1 rounded-lg bg-muted border border-border">
            Branch: {activeBranch?.code || "HQ"}
          </span>
        </div>
      </div>

      {errorMsg && <ErrorPanel title="Dashboard load error" message={errorMsg} onRetry={fetchDashboard} />}

      {/* Live Revenue, Collections & Operations KPIs (when reports.view permitted) */}
      {canViewReports && (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
              Live Branch Performance ({windowMode === "today" ? "Today" : "Trailing 30 Days"})
            </h3>
            {overview && (
              <span className="text-[11px] text-muted-foreground font-mono">
                {overview.boundary.from_date} to {overview.boundary.to_date} (
                {overview.boundary.timezone})
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {isLoading ? (
              <>
                <SkeletonCard />
                <SkeletonCard />
                <SkeletonCard />
                <SkeletonCard />
              </>
            ) : overview ? (
              <>
                <StatCard
                  title="Recognized Revenue"
                  value={fmtInr(overview.revenue.recognized_revenue)}
                  change={`${overview.appointments.completed_count} completed`}
                  trend="up"
                  period={`Booked pipeline: ${fmtInr(overview.revenue.active_booked_revenue)}`}
                  icon={<CheckCircle2 className="w-4 h-4" />}
                />
                <StatCard
                  title="Net Cash Collections"
                  value={fmtInr(overview.revenue.net_cash_collections)}
                  change={`Advance: ${fmtInr(overview.revenue.advance_collected)}`}
                  trend="up"
                  period={`Refunds: ${fmtInr(overview.revenue.refunds_processed)}`}
                  icon={<CreditCard className="w-4 h-4" />}
                />
                <StatCard
                  title="Appointments"
                  value={overview.appointments.total_valid_bookings}
                  change={`${overview.appointments.completion_rate_pct}% completed`}
                  trend="neutral"
                  period={`${overview.appointments.cancelled_count} cancelled • ${overview.appointments.no_show_count} no-show`}
                  icon={<Calendar className="w-4 h-4" />}
                />
                {walletSnap ? (
                  <StatCard
                    title="Completed AR / Wallet Liab."
                    value={fmtInr(overview.revenue.completed_unpaid_balance_due)}
                    change={`Wallet Liab: ${fmtInr(walletSnap.total_outstanding_liability)}`}
                    trend={Number(overview.revenue.completed_unpaid_balance_due) > 0 ? "down" : "neutral"}
                    period={`Upcoming due: ${fmtInr(overview.revenue.upcoming_balance_due)}`}
                    icon={<Wallet className="w-4 h-4" />}
                  />
                ) : (
                  <StatCard
                    title="Outstanding Balances"
                    value={fmtInr(overview.revenue.completed_unpaid_balance_due)}
                    change={`Upcoming due: ${fmtInr(overview.revenue.upcoming_balance_due)}`}
                    trend={Number(overview.revenue.completed_unpaid_balance_due) > 0 ? "down" : "neutral"}
                    period={`Wallet redeemed: ${fmtInr(overview.revenue.wallet_applied_completed)}`}
                    icon={<AlertTriangle className="w-4 h-4" />}
                  />
                )}
              </>
            ) : null}
          </div>
        </section>
      )}

      {/* Structural Database Directory Counts */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {isLoading ? (
          <>
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </>
        ) : (
          <>
            <StatCard
              title="Operational Branches"
              value={summary?.total_branches_count ?? 0}
              change="Live in DB"
              trend="up"
              period={summary?.active_branch_name ? `Active: ${summary.active_branch_name}` : "Configured"}
              icon={<Building2 className="w-4 h-4" />}
            />
            <StatCard
              title="Active Staff & Clients"
              value={`${summary?.active_staff_count ?? 0} / ${summary?.total_customers_count ?? 0}`}
              change="Staff / Customers"
              trend="neutral"
              period={`${summary?.active_services_count ?? 0} active services`}
              icon={<Users className="w-4 h-4" />}
            />
            <StatCard
              title="Today's Hours"
              value={summary?.active_branch_is_open_today ? "Open Today" : "Closed"}
              change={summary?.active_branch_today_hours || "Not Configured"}
              trend="neutral"
              period={summary?.active_branch_timezone || "Asia/Kolkata"}
              icon={<Clock className="w-4 h-4" />}
            />
            <StatCard
              title="Security Audit Trail"
              value={summary?.audit_events_count ?? 0}
              change="Immutable Log"
              trend="up"
              period="Append-only"
              icon={<ShieldCheck className="w-4 h-4" />}
            />
          </>
        )}
      </div>

      {/* Active Branch Context Card */}
      {activeBranch && (
        <Card className="bg-gradient-to-r from-card to-muted/20 border-border">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <MapPin className="w-4 h-4 text-primary" />
                <h3 className="text-base font-bold text-foreground">
                  Active Location: {activeBranch.name} ({activeBranch.city})
                </h3>
                <Badge variant={activeBranch.is_active ? "success" : "muted"} hasDot>
                  {activeBranch.is_active ? "Branch Online" : "Inactive"}
                </Badge>
              </div>
              <p className="text-xs text-muted-foreground flex items-center gap-2">
                <span>{activeBranch.address}</span>
                <span>•</span>
                <span>Phone: {activeBranch.phone}</span>
                <span>•</span>
                <span>Timezone: {activeBranch.timezone}</span>
              </p>
            </div>

            <div className="flex items-center gap-2.5">
              <Link href="/branches">
                <Button size="sm" variant="secondary" leftIcon={<Clock className="w-3.5 h-3.5" />}>
                  Edit Hours &amp; Holidays
                </Button>
              </Link>
              <Link href="/roles">
                <Button size="sm" variant="outline" leftIcon={<Lock className="w-3.5 h-3.5" />}>
                  Role Scopes
                </Button>
              </Link>
            </div>
          </div>
        </Card>
      )}

      {/* System Architecture & Module Status */}
      <section className="space-y-4">
        <div>
          <h3 className="text-sm font-bold tracking-tight text-foreground flex items-center gap-2">
            <span>Active Platform Modules</span>
          </h3>
          <p className="text-xs text-muted-foreground">
            Direct shortcuts across operational, billing, marketing, inventory, and reporting workflows.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {(summary?.modules || []).map((mod) => {
            const isLive = mod.status === "live";
            return (
              <Link key={mod.path} href={mod.path} className="group">
                <Card className="h-full transition-all group-hover:border-primary/50 group-hover:shadow-card flex flex-col justify-between">
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-xs text-foreground group-hover:text-primary transition-colors">
                        {mod.name}
                      </span>
                      <Badge variant={isLive ? "success" : "warning"} hasDot>
                        {isLive ? "Live" : mod.step}
                      </Badge>
                    </div>
                    <p className="text-xs text-muted-foreground leading-relaxed">
                      {mod.description}
                    </p>
                  </div>

                  <div className="pt-3 border-t border-border/60 flex items-center justify-between text-[11px] font-semibold text-primary">
                    <span>{isLive ? "Open Module" : `Scheduled in ${mod.step}`}</span>
                    <ArrowRight className="w-3.5 h-3.5 transition-transform group-hover:translate-x-1" />
                  </div>
                </Card>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
