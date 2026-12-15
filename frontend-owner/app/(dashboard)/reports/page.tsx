"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorPanel } from "@/components/ui/error-panel";
import { SkeletonCard } from "@/components/ui/skeleton";
import { StatCard } from "@/components/ui/stat-card";
import { AnalyticsChartsGrid } from "@/components/reports/analytics-charts-grid";
import {
  AlertTriangle,
  ArrowUpRight,
  Ban,
  BarChart3,
  Building2,
  Calendar,
  CheckCircle2,
  Clock,
  CreditCard,
  Download,
  Info,
  RefreshCw,
  Scissors,
  ShieldCheck,
  TrendingUp,
  UserCheck,
  Users,
  Wallet,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

type ReportTab =
  | "overview"
  | "finance"
  | "cancellations"
  | "services"
  | "staff"
  | "customers";

type DatePreset = "today" | "7d" | "30d" | "this_month" | "last_month" | "custom";

interface BoundaryMeta {
  from_date: string;
  to_date: string;
  timezone: string;
  branch_id?: string | null;
  branch_name?: string | null;
  branch_scope_label: string;
  authorized_branch_count: number;
  start_utc: string;
  end_utc: string;
  previous_from_date: string;
  previous_to_date: string;
}

interface RevenueDefinitions {
  active_booked_revenue: string | number;
  cancelled_noshow_booked_value: string | number;
  expired_hold_value: string | number;
  recognized_revenue: string | number;
  recognized_subtotal: string | number;
  recognized_discount_total: string | number;
  recognized_surge_total: string | number;
  recognized_tax_total: string | number;
  recognized_net_of_tax: string | number;
  average_completed_ticket: string | number;
  gross_collected_payments: string | number;
  refunds_processed: string | number;
  net_cash_collections: string | number;
  wallet_applied_completed: string | number;
  completed_unpaid_balance_due: string | number;
  upcoming_balance_due: string | number;
  advance_collected: string | number;
  pending_deposit_amount: string | number;
}

interface OverviewReport {
  boundary: BoundaryMeta;
  revenue: RevenueDefinitions;
  appointments: {
    total_valid_bookings: number;
    pending_payment_count: number;
    confirmed_count: number;
    checked_in_count: number;
    in_service_count: number;
    completed_count: number;
    cancelled_count: number;
    no_show_count: number;
    expired_count: number;
    completion_rate_pct: number;
    cancellation_rate_pct: number;
    noshow_rate_pct: number;
  };
  source_breakdown: {
    source: string;
    bookings_count: number;
    completed_count: number;
    cancelled_count: number;
    recognized_revenue: string | number;
  }[];
  daily_trend: {
    local_date: string;
    total_bookings: number;
    completed_bookings: number;
    cancelled_or_noshow: number;
    active_booked_revenue: string | number;
    recognized_revenue: string | number;
    collected_cash: string | number;
    refunded_cash: string | number;
  }[];
  comparison: {
    recognized_revenue_prev: string | number;
    recognized_revenue_delta_pct?: number | null;
    net_collections_prev: string | number;
    net_collections_delta_pct?: number | null;
    completed_bookings_prev: number;
    completed_bookings_delta_pct?: number | null;
  };
  definitions_notes: Record<string, string>;
}

interface FinanceReport {
  boundary: BoundaryMeta;
  revenue: RevenueDefinitions;
  deposits: {
    advance_required_on_valid_bookings: string | number;
    advance_collected: string | number;
    pending_payment_links_count: number;
    pending_payment_links_amount: string | number;
    forfeited_deposits: string | number;
    carried_to_wallet_deposits: string | number;
    refunded_deposits: string | number;
  };
  by_tender: {
    method: string;
    gateway: string;
    payments_count: number;
    gross_collected: string | number;
    refunded_amount: string | number;
    net_collected: string | number;
  }[];
  by_purpose: {
    purpose: string;
    payments_count: number;
    gross_collected: string | number;
    refunded_amount: string | number;
    net_collected: string | number;
  }[];
  unpaid_completed_appointments: {
    appointment_id: string;
    branch_id: string;
    branch_name: string;
    customer_id: string;
    customer_name: string;
    customer_phone: string;
    start_at: string;
    grand_total: string | number;
    advance_paid: string | number;
    wallet_applied: string | number;
    balance_due: string | number;
  }[];
}

interface CancellationReport {
  boundary: BoundaryMeta;
  total_valid_bookings: number;
  cancelled_count: number;
  noshow_count: number;
  cancellation_rate_pct: number;
  noshow_rate_pct: number;
  lost_booking_value: string | number;
  policy_records_count: number;
  force_majeure_count: number;
  total_forfeited: string | number;
  total_credited_to_wallet: string | number;
  total_refunded_to_source: string | number;
  by_outcome: {
    outcome: string;
    count: number;
    advance_paid_amount: string | number;
    forfeited_amount: string | number;
    credited_amount: string | number;
    refunded_amount: string | number;
  }[];
  by_initiator: {
    initiated_by: string;
    count: number;
    forfeited_amount: string | number;
    credited_amount: string | number;
    refunded_amount: string | number;
  }[];
  recent_records: {
    id: string;
    appointment_id: string;
    customer_name: string;
    initiated_by: string;
    outcome: string;
    hours_before_start: string | number;
    advance_paid_amount: string | number;
    forfeited_amount: string | number;
    credited_amount: string | number;
    refunded_amount: string | number;
    force_majeure_override: boolean;
    reason?: string | null;
    created_at: string;
  }[];
}

interface WalletLiabilityReport {
  boundary: BoundaryMeta;
  org_scope_note: string;
  total_outstanding_liability: string | number;
  open_lots_remaining_sum: string | number;
  audit_discrepancy: string | number;
  total_wallets_count: number;
  funded_wallets_count: number;
  expiring_14d_amount: string | number;
  expiring_30d_amount: string | number;
  period_flows: {
    credits_issued: string | number;
    redeemed_amount: string | number;
    expired_amount: string | number;
    manual_adjustments_net: string | number;
    net_period_change: string | number;
  };
  top_holders: {
    wallet_id: string;
    customer_id: string;
    customer_name: string;
    customer_phone: string;
    cached_balance: string | number;
    currency: string;
    updated_at: string;
  }[];
}

interface ServiceAnalyticsReport {
  boundary: BoundaryMeta;
  total_recognized_line_revenue: string | number;
  categories: {
    category_name: string;
    booked_lines: number;
    completed_lines: number;
    recognized_revenue: string | number;
    revenue_share_pct: number;
  }[];
  services: {
    service_id: string;
    service_name: string;
    category_name: string;
    booked_lines: number;
    completed_lines: number;
    cancelled_or_noshow_lines: number;
    recognized_revenue: string | number;
    revenue_share_pct: number;
    avg_price: string | number;
    avg_duration_min: number;
  }[];
}

interface StaffPerformanceItem {
  staff_id: string;
  staff_name: string;
  designation: string;
  branch_id: string;
  completed_appointments: number;
  completed_service_lines: number;
  cancelled_or_noshow_lines: number;
  cancellation_noshow_rate_pct: number;
  revenue_attributed: string | number;
  average_ticket: string | number;
  booked_minutes: number;
  scheduled_minutes: number;
  utilisation_pct: number;
  repeat_customers_count: number;
  repeat_rate_pct: number;
  net_commission: string | number;
  pending_approval_commission: string | number;
  approved_unpaid_commission: string | number;
  paid_commission: string | number;
}

interface CustomerTrendsReport {
  boundary: BoundaryMeta;
  total_org_customers: number;
  new_profiles_created: number;
  unique_visiting_customers: number;
  new_visiting_customers: number;
  returning_visiting_customers: number;
  repeat_visitor_share_pct: number;
  whatsapp_opt_in_count: number;
  whatsapp_opt_in_rate_pct: number;
  marketing_opt_in_count: number;
  marketing_opt_in_rate_pct: number;
  acquisition_sources: {
    source: string;
    profiles_count: number;
    share_pct: number;
  }[];
  daily_visits: {
    local_date: string;
    new_visitors: number;
    returning_visitors: number;
  }[];
  top_customers: {
    customer_id: string;
    full_name: string;
    phone_e164: string;
    completed_visits: number;
    recognized_spend: string | number;
    last_visit_at?: string | null;
  }[];
}

function fmtInr(v: string | number | null | undefined): string {
  const num = Number(v ?? 0);
  if (Number.isNaN(num)) return "₹0.00";
  return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function fmtDateStr(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatDelta(delta: number | null | undefined): {
  label: string;
  trend: "up" | "down" | "neutral";
} {
  if (delta === null || delta === undefined) {
    return { label: "Baseline", trend: "neutral" };
  }
  if (delta > 0) return { label: `+${delta}%`, trend: "up" };
  if (delta < 0) return { label: `${delta}%`, trend: "down" };
  return { label: "0%", trend: "neutral" };
}

export default function ReportsAnalyticsPage() {
  const { token, user, hasPermission } = useAuth();
  const { branches, activeBranch } = useBranch();

  const canViewReports = hasPermission("reports.view", activeBranch?.id);
  const canViewFinance = hasPermission("reports.finance", activeBranch?.id);
  const canViewStaff =
    hasPermission("reports.staff", activeBranch?.id) ||
    hasPermission("commissions.view", activeBranch?.id);
  const canViewAllBranches = useMemo(
    () =>
      Boolean(
        user?.roles?.some(
          (r) =>
            r.role === "owner" ||
            (r.branch_id == null &&
              (r.permissions?.includes("*") || r.permissions?.includes("reports.view")))
        )
      ),
    [user]
  );

  const today = useMemo(() => new Date(), []);
  const [preset, setPreset] = useState<DatePreset>("30d");
  const [fromDate, setFromDate] = useState<string>(() => {
    const d = new Date();
    d.setDate(d.getDate() - 29);
    return fmtDateStr(d);
  });
  const [toDate, setToDate] = useState<string>(() => fmtDateStr(today));
  const [selectedBranchId, setSelectedBranchId] = useState<string>("active");
  const [sourceFilter, setSourceFilter] = useState<string>("");
  const [staffFilter, setStaffFilter] = useState<string>("");
  const [activeTab, setActiveTab] = useState<ReportTab>("overview");
  const [showDefinitions, setShowDefinitions] = useState(false);

  const [staffOptions, setStaffOptions] = useState<{ id: string; display_name: string }[]>([]);
  const [overview, setOverview] = useState<OverviewReport | null>(null);
  const [finance, setFinance] = useState<FinanceReport | null>(null);
  const [cancellations, setCancellations] = useState<CancellationReport | null>(null);
  const [walletLiability, setWalletLiability] = useState<WalletLiabilityReport | null>(null);
  const [servicesReport, setServicesReport] = useState<ServiceAnalyticsReport | null>(null);
  const [staffPerf, setStaffPerf] = useState<StaffPerformanceItem[]>([]);
  const [customerTrends, setCustomerTrends] = useState<CustomerTrendsReport | null>(null);

  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [exporting, setExporting] = useState<boolean>(false);
  const [chartRenderKey, setChartRenderKey] = useState<number>(1);

  const effectiveBranchId = useMemo(() => {
    if (selectedBranchId === "all") return null;
    if (selectedBranchId === "active") return activeBranch?.id || null;
    return selectedBranchId || null;
  }, [selectedBranchId, activeBranch?.id]);

  const applyPreset = (p: DatePreset) => {
    setPreset(p);
    const now = new Date();
    if (p === "today") {
      const s = fmtDateStr(now);
      setFromDate(s);
      setToDate(s);
    } else if (p === "7d") {
      const s = new Date(now);
      s.setDate(s.getDate() - 6);
      setFromDate(fmtDateStr(s));
      setToDate(fmtDateStr(now));
    } else if (p === "30d") {
      const s = new Date(now);
      s.setDate(s.getDate() - 29);
      setFromDate(fmtDateStr(s));
      setToDate(fmtDateStr(now));
    } else if (p === "this_month") {
      const s = new Date(now.getFullYear(), now.getMonth(), 1);
      setFromDate(fmtDateStr(s));
      setToDate(fmtDateStr(now));
    } else if (p === "last_month") {
      const s = new Date(now.getFullYear(), now.getMonth() - 1, 1);
      const e = new Date(now.getFullYear(), now.getMonth(), 0);
      setFromDate(fmtDateStr(s));
      setToDate(fmtDateStr(e));
    }
  };

  const buildHeaders = useCallback((): Record<string, string> => {
    const h: Record<string, string> = {};
    if (token) h.Authorization = `Bearer ${token}`;
    if (effectiveBranchId) h["X-Branch-ID"] = effectiveBranchId;
    return h;
  }, [token, effectiveBranchId]);

  const buildQuery = useCallback(
    (extra: Record<string, string | null | undefined> = {}) => {
      const params = new URLSearchParams();
      if (fromDate) params.set("from_date", fromDate);
      if (toDate) params.set("to_date", toDate);
      if (effectiveBranchId) params.set("branch_id", effectiveBranchId);
      Object.entries(extra).forEach(([k, v]) => {
        if (v) params.set(k, v);
      });
      return params.toString();
    },
    [fromDate, toDate, effectiveBranchId]
  );

  // Load staff dropdown options for filter
  useEffect(() => {
    if (!token) return;
    const branchIdForStaff = effectiveBranchId || activeBranch?.id;
    if (!branchIdForStaff) return;
    fetch(`${API_BASE_URL}/branches/${branchIdForStaff}/staff`, {
      headers: { Authorization: `Bearer ${token}`, "X-Branch-ID": branchIdForStaff },
    })
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        if (Array.isArray(data)) setStaffOptions(data);
      })
      .catch(() => {});
  }, [token, effectiveBranchId, activeBranch?.id]);

  const loadReports = useCallback(async () => {
    if (!token || !canViewReports) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    const headers = buildHeaders();

    try {
      const overviewQs = buildQuery({
        source: sourceFilter || undefined,
        staff_id: staffFilter || undefined,
      });
      const baseQs = buildQuery();
      const serviceQs = buildQuery({ staff_id: staffFilter || undefined });

      const requests: Promise<Response>[] = [
        fetch(`${API_BASE_URL}/reports/overview?${overviewQs}`, { headers, cache: "no-store" }),
        fetch(`${API_BASE_URL}/reports/cancellations?${baseQs}`, { headers, cache: "no-store" }),
        fetch(`${API_BASE_URL}/reports/services?${serviceQs}`, { headers, cache: "no-store" }),
        fetch(`${API_BASE_URL}/reports/customers?${baseQs}`, { headers, cache: "no-store" }),
      ];

      if (canViewFinance) {
        requests.push(fetch(`${API_BASE_URL}/reports/finance?${baseQs}`, { headers, cache: "no-store" }));
        requests.push(fetch(`${API_BASE_URL}/reports/wallet-liability?${baseQs}`, { headers, cache: "no-store" }));
      }
      if (canViewStaff) {
        requests.push(fetch(`${API_BASE_URL}/reports/staff-performance?${baseQs}`, { headers, cache: "no-store" }));
      }

      const responses = await Promise.all(requests);
      const ovRes = responses[0];
      if (!ovRes.ok) {
        const errBody = await ovRes.json().catch(() => null);
        throw new Error(
          errBody?.error?.message || errBody?.detail || `Failed to load reports (${ovRes.status}).`
        );
      }
      const sectionErrors: string[] = [];
      const [ovData, cancData, srvData, custData] = await Promise.all([
        responses[0].json(),
        responses[1].ok ? responses[1].json() : (sectionErrors.push(`cancellations (${responses[1].status})`), null),
        responses[2].ok ? responses[2].json() : (sectionErrors.push(`services (${responses[2].status})`), null),
        responses[3].ok ? responses[3].json() : (sectionErrors.push(`customers (${responses[3].status})`), null),
      ]);

      setOverview(ovData);
      setCancellations(cancData);
      setServicesReport(srvData);
      setCustomerTrends(custData);

      let idx = 4;
      if (canViewFinance) {
        const finRes = responses[idx++];
        const walRes = responses[idx++];
        if (finRes?.ok) {
          setFinance(await finRes.json());
        } else {
          sectionErrors.push(`finance (${finRes?.status ?? "err"})`);
          setFinance(null);
        }
        if (walRes?.ok) {
          setWalletLiability(await walRes.json());
        } else {
          sectionErrors.push(`wallet (${walRes?.status ?? "err"})`);
          setWalletLiability(null);
        }
      } else {
        setFinance(null);
        setWalletLiability(null);
      }

      if (canViewStaff) {
        const stRes = responses[idx++];
        if (stRes?.ok) {
          setStaffPerf(await stRes.json());
        } else {
          sectionErrors.push(`staff (${stRes?.status ?? "err"})`);
          setStaffPerf([]);
        }
      } else {
        setStaffPerf([]);
      }
      if (sectionErrors.length > 0) {
        setErrorMsg(`Some report sections returned errors: ${sectionErrors.join(", ")}`);
      }
      setChartRenderKey((k) => k + 1);
    } catch (err: any) {
      setErrorMsg(err?.message || "Unable to load live reporting metrics.");
    } finally {
      setLoading(false);
    }
  }, [
    token,
    canViewReports,
    canViewFinance,
    canViewStaff,
    buildHeaders,
    buildQuery,
    sourceFilter,
    staffFilter,
  ]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleExportCsv = async (
    reportType: "overview" | "finance" | "cancellations" | "services" | "customers"
  ) => {
    if (!token || !canViewFinance) return;
    setExporting(true);
    try {
      const qs = buildQuery({ report_type: reportType });
      const res = await fetch(`${API_BASE_URL}/reports/export?${qs}`, {
        headers: buildHeaders(),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error?.message || "CSV export failed.");
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `salon360-${reportType}-${fromDate}-to-${toDate}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to export CSV.");
    } finally {
      setExporting(false);
    }
  };

  if (!canViewReports) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Reports & Financial Analytics"
          description="Live operational metrics, revenue definitions, collections, wallet liability, and customer trends."
        />
        <ErrorPanel
          title="Report Access Restricted"
          message="Your current role does not hold the 'reports.view' permission required to inspect branch or organization analytics."
        />
      </div>
    );
  }

  const maxDailyRev = Math.max(
    1,
    ...(overview?.daily_trend.map((d) =>
      Math.max(Number(d.recognized_revenue || 0), Number(d.collected_cash || 0))
    ) || [1])
  );

  const exportTypeForTab: "overview" | "finance" | "cancellations" | "services" | "customers" =
    activeTab === "staff" ? "overview" : activeTab;

  const revDelta = formatDelta(overview?.comparison.recognized_revenue_delta_pct);
  const cashDelta = formatDelta(overview?.comparison.net_collections_delta_pct);
  const compDelta = formatDelta(overview?.comparison.completed_bookings_delta_pct);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports & Business Analytics"
        description="Authentic database metrics separating booked pipeline, recognized service revenue, cash collections, refunds, wallet liability, and outstanding receivables."
        badge={
          <Badge variant="success" hasDot>
            {overview?.boundary.timezone || activeBranch?.timezone || "Asia/Kolkata"}
          </Badge>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowDefinitions((v) => !v)}
              leftIcon={<Info className="w-3.5 h-3.5" />}
            >
              {showDefinitions ? "Hide Formulas" : "Metric Definitions"}
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={loadReports}
              disabled={loading}
              leftIcon={<RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />}
            >
              Refresh
            </Button>
            {canViewFinance && (
              <Button
                variant="primary"
                size="sm"
                onClick={() => handleExportCsv(exportTypeForTab)}
                disabled={exporting || loading}
                leftIcon={<Download className="w-3.5 h-3.5" />}
              >
                {exporting ? "Exporting..." : `Export ${exportTypeForTab.toUpperCase()} CSV`}
              </Button>
            )}
          </div>
        }
      />

      {/* Metric Boundary & Accounting Disclosure */}
      {showDefinitions && (
        <Card className="border-primary/30 bg-primary/5">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-primary" />
              Metric Formulas & Date/Time/Branch Boundaries
            </CardTitle>
            <CardDescription className="text-xs">
              Window: <strong>{overview?.boundary.from_date || fromDate}</strong> to{" "}
              <strong>{overview?.boundary.to_date || toDate}</strong> (
              {overview?.boundary.timezone || "Asia/Kolkata"}) • Scope:{" "}
              <strong>{overview?.boundary.branch_scope_label || activeBranch?.name}</strong>
            </CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-card border border-border space-y-1">
              <p className="font-bold text-foreground">Active Booked Revenue (Pipeline)</p>
              <p className="text-muted-foreground">
                Sum of <code>appointments.grand_total</code> for scheduled slots (
                <code>pending_payment</code>, <code>confirmed</code>, <code>checked_in</code>,{" "}
                <code>in_service</code>, <code>completed</code>). Excludes expired deposit holds.
              </p>
            </div>
            <div className="p-3 rounded-xl bg-card border border-border space-y-1">
              <p className="font-bold text-foreground">Completed / Recognized Revenue</p>
              <p className="text-muted-foreground">
                Accrual service revenue strictly from <code>status = &apos;completed&apos;</code>{" "}
                appointments (<code>grand_total</code>, net-of-tax &amp; discount breakdown shown).
              </p>
            </div>
            <div className="p-3 rounded-xl bg-card border border-border space-y-1">
              <p className="font-bold text-foreground">Net Cash Collections</p>
              <p className="text-muted-foreground">
                Verified captured payments (<code>paid</code>, <code>partially_refunded</code>,{" "}
                <code>refunded</code>) by capture timestamp minus <code>processed</code>/
                <code>manual</code> refunds. Excludes wallet drawdowns.
              </p>
            </div>
            <div className="p-3 rounded-xl bg-card border border-border space-y-1">
              <p className="font-bold text-foreground">Wallet Applied vs Liability</p>
              <p className="text-muted-foreground">
                Redemptions on completed visits reduce <code>wallets.cached_balance</code>; they are
                never counted as fresh cash collections. Wallet liability is organization-scoped.
              </p>
            </div>
            <div className="p-3 rounded-xl bg-card border border-border space-y-1">
              <p className="font-bold text-foreground">Outstanding Receivables (Completed AR)</p>
              <p className="text-muted-foreground">
                Unpaid <code>balance_due &gt; 0</code> on already <strong>completed</strong>{" "}
                appointments — separated from future/in-progress booking balances.
              </p>
            </div>
            <div className="p-3 rounded-xl bg-card border border-border space-y-1">
              <p className="font-bold text-foreground">Cancellations &amp; Deposits</p>
              <p className="text-muted-foreground">
                Cancel/no-show rates divide by non-expired bookings; forfeited, wallet-credited, and
                refunded advances come from <code>cancellation_records</code>.
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Filter & Branch Context Bar */}
      <Card>
        <CardContent className="pt-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  ["today", "Today"],
                  ["7d", "Last 7 Days"],
                  ["30d", "Last 30 Days"],
                  ["this_month", "This Month"],
                  ["last_month", "Last Month"],
                ] as [DatePreset, string][]
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => applyPreset(key)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                    preset === key
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-background text-muted-foreground border-border hover:bg-muted"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <div className="flex items-center gap-1.5">
                <span className="text-muted-foreground font-medium">From</span>
                <input
                  type="date"
                  value={fromDate}
                  onChange={(e) => {
                    setPreset("custom");
                    setFromDate(e.target.value);
                  }}
                  className="px-2.5 py-1.5 rounded-lg border border-border bg-background text-xs"
                />
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-muted-foreground font-medium">To</span>
                <input
                  type="date"
                  value={toDate}
                  onChange={(e) => {
                    setPreset("custom");
                    setToDate(e.target.value);
                  }}
                  className="px-2.5 py-1.5 rounded-lg border border-border bg-background text-xs"
                />
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-border/60">
            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-muted-foreground flex items-center gap-1">
                <Building2 className="w-3.5 h-3.5" /> Branch Scope
              </label>
              <select
                value={selectedBranchId}
                onChange={(e) => setSelectedBranchId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-border bg-background text-xs"
              >
                <option value="active">
                  Active Branch ({activeBranch ? `${activeBranch.name} - ${activeBranch.code}` : "Default"})
                </option>
                {canViewAllBranches && (
                  <option value="all">All Organization Branches (Consolidated)</option>
                )}
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.code}) — {b.timezone}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-muted-foreground flex items-center gap-1">
                <Calendar className="w-3.5 h-3.5" /> Booking Source Filter (Overview)
              </label>
              <select
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-border bg-background text-xs"
              >
                <option value="">All Sources</option>
                <option value="dashboard">Dashboard / Walk-In Counter</option>
                <option value="online">Online Booking Portal</option>
                <option value="whatsapp">WhatsApp / AI Receptionist</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-muted-foreground flex items-center gap-1">
                <UserCheck className="w-3.5 h-3.5" /> Staff Filter (Overview &amp; Services)
              </label>
              <select
                value={staffFilter}
                onChange={(e) => setStaffFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-border bg-background text-xs"
              >
                <option value="">All Staff Members</option>
                {staffOptions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.display_name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {errorMsg && (
        <ErrorPanel title="Could not load report data" message={errorMsg} onRetry={loadReports} />
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-3">
        {(
          [
            ["overview", "Overview & Revenue Bases", BarChart3, true],
            ["finance", "Collections, Deposits & AR", CreditCard, canViewFinance],
            ["cancellations", "Cancellations & Wallet Liability", Wallet, true],
            ["services", "Services & Categories", Scissors, true],
            ["staff", "Staff Performance", UserCheck, canViewStaff],
            ["customers", "Customer Trends", Users, true],
          ] as [ReportTab, string, React.ComponentType<{ className?: string }>, boolean][]
        )
          .filter(([, , , visible]) => visible)
          .map(([tabKey, label, Icon]) => (
            <button
              key={tabKey}
              type="button"
              onClick={() => setActiveTab(tabKey)}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all ${
                activeTab === tabKey
                  ? "bg-primary text-primary-foreground shadow-sm"
                  : "bg-card border border-border text-muted-foreground hover:text-foreground hover:bg-muted/60"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
            </button>
          ))}
      </div>

      {/* Loading State */}
      {loading && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      )}

      {/* TAB 1: EXECUTIVE OVERVIEW & REVENUE DEFINITIONS */}
      {!loading && activeTab === "overview" && overview && (
        <div className="space-y-6">
          {/* Primary Financial Integrity KPIs */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              title="Recognized Revenue (Completed)"
              value={fmtInr(overview.revenue.recognized_revenue)}
              change={revDelta.label}
              trend={revDelta.trend}
              period={`vs ${overview.boundary.previous_from_date}`}
              icon={<CheckCircle2 className="w-4 h-4" />}
            />
            <StatCard
              title="Active Booked Pipeline"
              value={fmtInr(overview.revenue.active_booked_revenue)}
              change={`${overview.appointments.total_valid_bookings} valid bookings`}
              trend="neutral"
              period={`Excl. ${fmtInr(overview.revenue.expired_hold_value)} expired`}
              icon={<Calendar className="w-4 h-4" />}
            />
            <StatCard
              title="Net Cash Collections"
              value={fmtInr(overview.revenue.net_cash_collections)}
              change={cashDelta.label}
              trend={cashDelta.trend}
              period={`Gross ${fmtInr(overview.revenue.gross_collected_payments)} - Refunds ${fmtInr(
                overview.revenue.refunds_processed
              )}`}
              icon={<CreditCard className="w-4 h-4" />}
            />
            <StatCard
              title="Completed Unpaid AR"
              value={fmtInr(overview.revenue.completed_unpaid_balance_due)}
              change={`Upcoming due: ${fmtInr(overview.revenue.upcoming_balance_due)}`}
              trend={Number(overview.revenue.completed_unpaid_balance_due) > 0 ? "down" : "up"}
              period={`Wallet redeemed: ${fmtInr(overview.revenue.wallet_applied_completed)}`}
              icon={<AlertTriangle className="w-4 h-4" />}
            />
          </div>

          {/* Live Animated 4-Chart Visualization Suite */}
          <AnalyticsChartsGrid
            dailyTrend={overview.daily_trend || []}
            categories={servicesReport?.categories || []}
            staffRows={staffPerf || []}
            renderKey={chartRenderKey}
          />

          {/* Recognition Breakdown + Appointment Funnel */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Revenue Waterfall &amp; Definitions</CardTitle>
                <CardDescription className="text-xs">
                  Accrual recognition components vs. cash-basis settlement for{" "}
                  {overview.boundary.branch_scope_label}.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                <div className="flex justify-between py-1.5 border-b border-border/60">
                  <span className="text-muted-foreground">Completed Service Subtotal (Catalog)</span>
                  <span className="font-mono font-semibold">
                    {fmtInr(overview.revenue.recognized_subtotal)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60">
                  <span className="text-muted-foreground">Discounts Applied on Completed</span>
                  <span className="font-mono text-rose-600">
                    -{fmtInr(overview.revenue.recognized_discount_total)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60">
                  <span className="text-muted-foreground">Urgent / Peak Surge Added</span>
                  <span className="font-mono text-emerald-600">
                    +{fmtInr(overview.revenue.recognized_surge_total)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60">
                  <span className="text-muted-foreground">Taxes Included (GST / Service Tax)</span>
                  <span className="font-mono">{fmtInr(overview.revenue.recognized_tax_total)}</span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60 font-semibold">
                  <span>Recognized Revenue (Net of Tax)</span>
                  <span className="font-mono">{fmtInr(overview.revenue.recognized_net_of_tax)}</span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60 font-bold text-foreground">
                  <span>Total Recognized Revenue (Grand Total)</span>
                  <span className="font-mono">{fmtInr(overview.revenue.recognized_revenue)}</span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60">
                  <span className="text-muted-foreground">Average Completed Ticket Size</span>
                  <span className="font-mono font-semibold">
                    {fmtInr(overview.revenue.average_completed_ticket)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5 border-b border-border/60">
                  <span className="text-muted-foreground">
                    Non-Cash Prepaid Wallet Applied (Completed)
                  </span>
                  <span className="font-mono font-semibold text-amber-600">
                    {fmtInr(overview.revenue.wallet_applied_completed)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5">
                  <span className="text-muted-foreground">
                    Lost Value (Cancelled + No-Show Bookings)
                  </span>
                  <span className="font-mono text-rose-600">
                    {fmtInr(overview.revenue.cancelled_noshow_booked_value)}
                  </span>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-sm">Appointment Status Breakdown</CardTitle>
                    <CardDescription className="text-xs">
                      Completion rate: <strong>{overview.appointments.completion_rate_pct}%</strong>{" "}
                      ({compDelta.label} vs prior period)
                    </CardDescription>
                  </div>
                  <Badge variant="primary">
                    {overview.appointments.total_valid_bookings} valid
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                  {[
                    ["Completed", overview.appointments.completed_count, "text-emerald-700 bg-emerald-50 border-emerald-200"],
                    ["Confirmed", overview.appointments.confirmed_count, "text-sky-700 bg-sky-50 border-sky-200"],
                    ["Checked In / Live", overview.appointments.checked_in_count + overview.appointments.in_service_count, "text-indigo-700 bg-indigo-50 border-indigo-200"],
                    ["Pending Deposit", overview.appointments.pending_payment_count, "text-amber-700 bg-amber-50 border-amber-200"],
                    ["Cancelled", overview.appointments.cancelled_count, "text-rose-700 bg-rose-50 border-rose-200"],
                    ["No-Show", overview.appointments.no_show_count, "text-rose-700 bg-rose-50 border-rose-200"],
                    ["Expired Holds", overview.appointments.expired_count, "text-slate-600 bg-slate-50 border-slate-200"],
                    ["Cancel + No-Show %", `${(overview.appointments.cancellation_rate_pct + overview.appointments.noshow_rate_pct).toFixed(1)}%`, "text-foreground bg-muted border-border"],
                  ].map(([lbl, cnt, cls]) => (
                    <div key={String(lbl)} className={`p-3 rounded-xl border ${cls}`}>
                      <p className="text-[11px] font-medium opacity-80">{lbl}</p>
                      <p className="text-lg font-black mt-0.5">{cnt}</p>
                    </div>
                  ))}
                </div>

                {/* Source Mix */}
                <div className="pt-3 border-t border-border/60">
                  <p className="text-xs font-bold mb-2">Bookings &amp; Recognized Revenue by Source</p>
                  {overview.source_breakdown.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No non-expired bookings recorded in this period.
                    </p>
                  ) : (
                    <div className="space-y-1.5">
                      {overview.source_breakdown.map((src) => (
                        <div
                          key={src.source}
                          className="flex items-center justify-between text-xs py-1 px-2.5 rounded-lg bg-muted/40"
                        >
                          <span className="font-semibold capitalize">{src.source}</span>
                          <div className="flex items-center gap-4 text-muted-foreground">
                            <span>{src.bookings_count} booked</span>
                            <span>{src.completed_count} completed</span>
                            <span className="font-mono font-bold text-foreground">
                              {fmtInr(src.recognized_revenue)}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Daily Trend Bars */}
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                Daily Recognized Service Revenue vs. Cash Collections
              </CardTitle>
              <CardDescription className="text-xs">
                Grouped by local calendar date ({overview.boundary.timezone}). Indigo = Completed
                Recognized Revenue, Emerald = Gross Cash Collected.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {overview.appointments.total_valid_bookings === 0 &&
              Number(overview.revenue.gross_collected_payments) === 0 ? (
                <EmptyState
                  title="No activity in selected window"
                  description="There are no appointments or verified payments matching this date range and branch filter."
                  actionLabel="Reset to Last 30 Days"
                  onAction={() => {
                    applyPreset("30d");
                    setSourceFilter("");
                    setStaffFilter("");
                  }}
                />
              ) : (
                <div className="space-y-3">
                  <div className="flex items-end gap-1.5 h-44 pt-4 overflow-x-auto pb-2">
                    {overview.daily_trend.map((pt) => {
                      const recH = Math.max(
                        4,
                        Math.round((Number(pt.recognized_revenue) / maxDailyRev) * 140)
                      );
                      const cashH = Math.max(
                        4,
                        Math.round((Number(pt.collected_cash) / maxDailyRev) * 140)
                      );
                      return (
                        <div
                          key={pt.local_date}
                          className="flex-1 min-w-[20px] flex flex-col items-center gap-1 group"
                          title={`${pt.local_date}: ${pt.total_bookings} bookings | Recognized ${fmtInr(
                            pt.recognized_revenue
                          )} | Collected ${fmtInr(pt.collected_cash)}`}
                        >
                          <div className="flex items-end gap-0.5 h-36">
                            <div
                              className="w-2.5 rounded-t bg-primary/85 group-hover:bg-primary transition-all"
                              style={{ height: `${recH}px` }}
                            />
                            <div
                              className="w-2.5 rounded-t bg-emerald-500/80 group-hover:bg-emerald-600 transition-all"
                              style={{ height: `${cashH}px` }}
                            />
                          </div>
                          <span className="text-[9px] font-mono text-muted-foreground">
                            {pt.local_date.slice(5)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* TAB 2: COLLECTIONS, DEPOSITS & AR */}
      {!loading && activeTab === "finance" && canViewFinance && (
        <div className="space-y-6">
          {!finance ? (
            <EmptyState
              title="Finance data unavailable"
              description="No payment or deposit records were returned for this selection."
            />
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <StatCard
                  title="Gross Collected Cash"
                  value={fmtInr(finance.revenue.gross_collected_payments)}
                  change="Captured payments"
                  trend="up"
                  period={`Net after refunds: ${fmtInr(finance.revenue.net_cash_collections)}`}
                  icon={<CreditCard className="w-4 h-4" />}
                />
                <StatCard
                  title="Advance Deposits Collected"
                  value={fmtInr(finance.deposits.advance_collected)}
                  change={`Required: ${fmtInr(finance.deposits.advance_required_on_valid_bookings)}`}
                  trend="neutral"
                  period={`Pending links: ${finance.deposits.pending_payment_links_count} (${fmtInr(
                    finance.deposits.pending_payment_links_amount
                  )})`}
                  icon={<Clock className="w-4 h-4" />}
                />
                <StatCard
                  title="Refunds Processed"
                  value={fmtInr(finance.revenue.refunds_processed)}
                  change={`Cancelled refunds: ${fmtInr(finance.deposits.refunded_deposits)}`}
                  trend={Number(finance.revenue.refunds_processed) > 0 ? "down" : "neutral"}
                  period={`Forfeited advances: ${fmtInr(finance.deposits.forfeited_deposits)}`}
                  icon={<Ban className="w-4 h-4" />}
                />
                <StatCard
                  title="Completed AR (Unpaid)"
                  value={fmtInr(finance.revenue.completed_unpaid_balance_due)}
                  change={`${finance.unpaid_completed_appointments.length} invoices due`}
                  trend={Number(finance.revenue.completed_unpaid_balance_due) > 0 ? "down" : "up"}
                  period={`Carried to wallet: ${fmtInr(finance.deposits.carried_to_wallet_deposits)}`}
                  icon={<AlertTriangle className="w-4 h-4" />}
                />
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Collections by Payment Mode (Tender)</CardTitle>
                    <CardDescription className="text-xs">
                      Verified captured payments grouped by method and gateway.
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    {finance.by_tender.length === 0 ? (
                      <p className="text-xs text-muted-foreground">No captured payments in range.</p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="border-b border-border text-left text-muted-foreground">
                              <th className="py-2 font-semibold">Method / Gateway</th>
                              <th className="py-2 font-semibold text-right">Count</th>
                              <th className="py-2 font-semibold text-right">Gross</th>
                              <th className="py-2 font-semibold text-right">Refunded</th>
                              <th className="py-2 font-semibold text-right">Net Cash</th>
                            </tr>
                          </thead>
                          <tbody>
                            {finance.by_tender.map((t, idx) => (
                              <tr key={`${t.method}-${t.gateway}-${idx}`} className="border-b border-border/50">
                                <td className="py-2 font-medium uppercase">
                                  {t.method} <span className="text-muted-foreground normal-case">({t.gateway})</span>
                                </td>
                                <td className="py-2 text-right">{t.payments_count}</td>
                                <td className="py-2 text-right font-mono">{fmtInr(t.gross_collected)}</td>
                                <td className="py-2 text-right font-mono text-rose-600">
                                  {fmtInr(t.refunded_amount)}
                                </td>
                                <td className="py-2 text-right font-mono font-bold">
                                  {fmtInr(t.net_collected)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Collections by Purpose</CardTitle>
                    <CardDescription className="text-xs">
                      Separates appointment deposits, final balance settlements, packages &amp; memberships.
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    {finance.by_purpose.length === 0 ? (
                      <p className="text-xs text-muted-foreground">No captured payments in range.</p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="border-b border-border text-left text-muted-foreground">
                              <th className="py-2 font-semibold">Purpose</th>
                              <th className="py-2 font-semibold text-right">Count</th>
                              <th className="py-2 font-semibold text-right">Gross</th>
                              <th className="py-2 font-semibold text-right">Refunded</th>
                              <th className="py-2 font-semibold text-right">Net Cash</th>
                            </tr>
                          </thead>
                          <tbody>
                            {finance.by_purpose.map((p) => (
                              <tr key={p.purpose} className="border-b border-border/50">
                                <td className="py-2 font-medium capitalize">{p.purpose}</td>
                                <td className="py-2 text-right">{p.payments_count}</td>
                                <td className="py-2 text-right font-mono">{fmtInr(p.gross_collected)}</td>
                                <td className="py-2 text-right font-mono text-rose-600">
                                  {fmtInr(p.refunded_amount)}
                                </td>
                                <td className="py-2 text-right font-mono font-bold">
                                  {fmtInr(p.net_collected)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>

              {/* Unpaid Completed AR Table */}
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <div>
                      <CardTitle className="text-sm">
                        Completed Appointments with Outstanding Balance Due
                      </CardTitle>
                      <CardDescription className="text-xs">
                        Follow up on rendered appointments where <code>balance_due &gt; 0</code>.
                      </CardDescription>
                    </div>
                    <Link href="/payments">
                      <Button size="sm" variant="outline" rightIcon={<ArrowUpRight className="w-3.5 h-3.5" />}>
                        Open Register
                      </Button>
                    </Link>
                  </div>
                </CardHeader>
                <CardContent>
                  {finance.unpaid_completed_appointments.length === 0 ? (
                    <EmptyState
                      title="Zero unpaid completed invoices"
                      description="All completed appointments in this date range have been fully settled."
                    />
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-border text-left text-muted-foreground">
                            <th className="py-2 font-semibold">Client</th>
                            <th className="py-2 font-semibold">Branch</th>
                            <th className="py-2 font-semibold">Service Date</th>
                            <th className="py-2 font-semibold text-right">Grand Total</th>
                            <th className="py-2 font-semibold text-right">Paid / Wallet</th>
                            <th className="py-2 font-semibold text-right">Balance Due</th>
                          </tr>
                        </thead>
                        <tbody>
                          {finance.unpaid_completed_appointments.map((ar) => (
                            <tr key={ar.appointment_id} className="border-b border-border/50">
                              <td className="py-2">
                                <p className="font-semibold">{ar.customer_name}</p>
                                <p className="text-[11px] text-muted-foreground">{ar.customer_phone}</p>
                              </td>
                              <td className="py-2">{ar.branch_name}</td>
                              <td className="py-2 font-mono">
                                {new Date(ar.start_at).toLocaleDateString()}
                              </td>
                              <td className="py-2 text-right font-mono">{fmtInr(ar.grand_total)}</td>
                              <td className="py-2 text-right font-mono">
                                {fmtInr(Number(ar.advance_paid) + Number(ar.wallet_applied))}
                              </td>
                              <td className="py-2 text-right font-mono font-bold text-rose-600">
                                {fmtInr(ar.balance_due)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </CardContent>
              </Card>
            </>
          )}
        </div>
      )}

      {/* TAB 3: CANCELLATIONS & WALLET LIABILITY */}
      {!loading && activeTab === "cancellations" && (
        <div className="space-y-6">
          {cancellations && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <StatCard
                  title="Cancellations & No-Shows"
                  value={cancellations.cancelled_count + cancellations.noshow_count}
                  change={`${cancellations.cancellation_rate_pct}% cancel / ${cancellations.noshow_rate_pct}% no-show`}
                  trend="neutral"
                  period={`Out of ${cancellations.total_valid_bookings} valid bookings`}
                  icon={<Ban className="w-4 h-4" />}
                />
                <StatCard
                  title="Lost Scheduled Value"
                  value={fmtInr(cancellations.lost_booking_value)}
                  change={`${cancellations.policy_records_count} policy resolutions`}
                  trend="down"
                  period={`Force majeure overrides: ${cancellations.force_majeure_count}`}
                  icon={<AlertTriangle className="w-4 h-4" />}
                />
                <StatCard
                  title="Forfeited Advances"
                  value={fmtInr(cancellations.total_forfeited)}
                  change="Retained under policy"
                  trend="up"
                  period={`Wallet credits issued: ${fmtInr(cancellations.total_credited_to_wallet)}`}
                  icon={<ShieldCheck className="w-4 h-4" />}
                />
                {walletLiability ? (
                  <StatCard
                    title="Org Wallet Liability"
                    value={fmtInr(walletLiability.total_outstanding_liability)}
                    change={`${walletLiability.funded_wallets_count} funded wallets`}
                    trend="neutral"
                    period={`Expiring 30d: ${fmtInr(walletLiability.expiring_30d_amount)}`}
                    icon={<Wallet className="w-4 h-4" />}
                  />
                ) : (
                  <StatCard
                    title="Refunded on Cancel"
                    value={fmtInr(cancellations.total_refunded_to_source)}
                    change="Returned to source"
                    trend="neutral"
                    period="Cancellation ledger"
                    icon={<CreditCard className="w-4 h-4" />}
                  />
                )}
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Cancellation Policy Outcomes</CardTitle>
                    <CardDescription className="text-xs">
                      Breakdown of advance deposits across cancellation outcomes and initiators.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {cancellations.by_outcome.length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        No cancellation policy resolutions logged in this window.
                      </p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="border-b border-border text-left text-muted-foreground">
                              <th className="py-2 font-semibold">Outcome</th>
                              <th className="py-2 font-semibold text-right">Count</th>
                              <th className="py-2 font-semibold text-right">Forfeited</th>
                              <th className="py-2 font-semibold text-right">Wallet Credit</th>
                              <th className="py-2 font-semibold text-right">Refunded</th>
                            </tr>
                          </thead>
                          <tbody>
                            {cancellations.by_outcome.map((o) => (
                              <tr key={o.outcome} className="border-b border-border/50">
                                <td className="py-2 font-medium">{o.outcome}</td>
                                <td className="py-2 text-right">{o.count}</td>
                                <td className="py-2 text-right font-mono">{fmtInr(o.forfeited_amount)}</td>
                                <td className="py-2 text-right font-mono">{fmtInr(o.credited_amount)}</td>
                                <td className="py-2 text-right font-mono">{fmtInr(o.refunded_amount)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </CardContent>
                </Card>

                {walletLiability && (
                  <Card>
                    <CardHeader>
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <CardTitle className="text-sm">
                            Organization Customer Wallet Liability &amp; Audit
                          </CardTitle>
                          <CardDescription className="text-xs">
                            {walletLiability.org_scope_note}
                          </CardDescription>
                        </div>
                        <Badge
                          variant={
                            Number(walletLiability.audit_discrepancy) === 0 ? "success" : "warning"
                          }
                        >
                          {Number(walletLiability.audit_discrepancy) === 0
                            ? "Lots Reconciled"
                            : `Diff: ${fmtInr(walletLiability.audit_discrepancy)}`}
                        </Badge>
                      </div>
                    </CardHeader>
                    <CardContent className="space-y-2 text-xs">
                      <div className="flex justify-between py-1 border-b border-border/50">
                        <span className="text-muted-foreground">Cached Balance Liability</span>
                        <span className="font-mono font-bold">
                          {fmtInr(walletLiability.total_outstanding_liability)}
                        </span>
                      </div>
                      <div className="flex justify-between py-1 border-b border-border/50">
                        <span className="text-muted-foreground">Open Non-Expired Lots Sum</span>
                        <span className="font-mono">{fmtInr(walletLiability.open_lots_remaining_sum)}</span>
                      </div>
                      <div className="flex justify-between py-1 border-b border-border/50">
                        <span className="text-muted-foreground">Expiring in 14 Days / 30 Days</span>
                        <span className="font-mono">
                          {fmtInr(walletLiability.expiring_14d_amount)} /{" "}
                          {fmtInr(walletLiability.expiring_30d_amount)}
                        </span>
                      </div>
                      <div className="flex justify-between py-1 border-b border-border/50">
                        <span className="text-muted-foreground">Period Credits Issued</span>
                        <span className="font-mono text-emerald-600">
                          +{fmtInr(walletLiability.period_flows.credits_issued)}
                        </span>
                      </div>
                      <div className="flex justify-between py-1 border-b border-border/50">
                        <span className="text-muted-foreground">Period Booking Redemptions</span>
                        <span className="font-mono text-amber-600">
                          -{fmtInr(walletLiability.period_flows.redeemed_amount)}
                        </span>
                      </div>
                      <div className="flex justify-between py-1">
                        <span className="text-muted-foreground">Period Expiries</span>
                        <span className="font-mono text-rose-600">
                          -{fmtInr(walletLiability.period_flows.expired_amount)}
                        </span>
                      </div>
                    </CardContent>
                  </Card>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB 4: SERVICES & CATEGORIES */}
      {!loading && activeTab === "services" && servicesReport && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Category Revenue Share</CardTitle>
                <CardDescription className="text-xs">
                  Recognized line total: {fmtInr(servicesReport.total_recognized_line_revenue)}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {servicesReport.categories.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No service lines in period.</p>
                ) : (
                  servicesReport.categories.map((cat) => (
                    <div key={cat.category_name} className="space-y-1 text-xs">
                      <div className="flex justify-between">
                        <span className="font-semibold">{cat.category_name}</span>
                        <span className="font-mono">
                          {fmtInr(cat.recognized_revenue)} ({cat.revenue_share_pct}%)
                        </span>
                      </div>
                      <div className="h-2 rounded-full bg-muted overflow-hidden">
                        <div
                          className="h-full bg-primary rounded-full"
                          style={{ width: `${Math.min(100, cat.revenue_share_pct)}%` }}
                        />
                      </div>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="text-sm">Service Performance Leaderboard</CardTitle>
                <CardDescription className="text-xs">
                  Completed line-item revenue, booking conversion, and average ticket per service.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {servicesReport.services.length === 0 ? (
                  <EmptyState
                    title="No service lines recorded"
                    description="No appointments with service items occurred within the selected dates."
                  />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="border-b border-border text-left text-muted-foreground">
                          <th className="py-2 font-semibold">Service</th>
                          <th className="py-2 font-semibold">Category</th>
                          <th className="py-2 font-semibold text-right">Booked</th>
                          <th className="py-2 font-semibold text-right">Completed</th>
                          <th className="py-2 font-semibold text-right">Lost</th>
                          <th className="py-2 font-semibold text-right">Recognized Rev</th>
                          <th className="py-2 font-semibold text-right">Share</th>
                          <th className="py-2 font-semibold text-right">Avg Price</th>
                        </tr>
                      </thead>
                      <tbody>
                        {servicesReport.services.map((s) => (
                          <tr key={s.service_id} className="border-b border-border/50">
                            <td className="py-2 font-semibold">{s.service_name}</td>
                            <td className="py-2 text-muted-foreground">{s.category_name}</td>
                            <td className="py-2 text-right">{s.booked_lines}</td>
                            <td className="py-2 text-right">{s.completed_lines}</td>
                            <td className="py-2 text-right text-rose-600">
                              {s.cancelled_or_noshow_lines}
                            </td>
                            <td className="py-2 text-right font-mono font-bold">
                              {fmtInr(s.recognized_revenue)}
                            </td>
                            <td className="py-2 text-right">{s.revenue_share_pct}%</td>
                            <td className="py-2 text-right font-mono">{fmtInr(s.avg_price)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}

      {/* TAB 5: STAFF PERFORMANCE */}
      {!loading && activeTab === "staff" && canViewStaff && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-sm">Staff Performance, Utilisation &amp; Commissions</CardTitle>
                <CardDescription className="text-xs">
                  Service revenue attributed, shift utilisation %, repeat rate, and commission payout state.
                </CardDescription>
              </div>
              <Link href="/commissions">
                <Button size="sm" variant="outline" rightIcon={<ArrowUpRight className="w-3.5 h-3.5" />}>
                  Manage Commissions
                </Button>
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {staffPerf.length === 0 ? (
              <EmptyState
                title="No staff performance data"
                description="No active staff or completed services matched the selected branch and period."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2 font-semibold">Staff Member</th>
                      <th className="py-2 font-semibold text-right">Completed Appts</th>
                      <th className="py-2 font-semibold text-right">Cancel/NS %</th>
                      <th className="py-2 font-semibold text-right">Revenue Attributed</th>
                      <th className="py-2 font-semibold text-right">Avg Ticket</th>
                      <th className="py-2 font-semibold text-right">Utilisation %</th>
                      <th className="py-2 font-semibold text-right">Repeat %</th>
                      <th className="py-2 font-semibold text-right">Net Commission</th>
                    </tr>
                  </thead>
                  <tbody>
                    {staffPerf.map((st) => (
                      <tr key={st.staff_id} className="border-b border-border/50">
                        <td className="py-2">
                          <p className="font-semibold">{st.staff_name}</p>
                          <p className="text-[11px] text-muted-foreground">{st.designation}</p>
                        </td>
                        <td className="py-2 text-right">{st.completed_appointments}</td>
                        <td className="py-2 text-right">{st.cancellation_noshow_rate_pct}%</td>
                        <td className="py-2 text-right font-mono font-bold">
                          {fmtInr(st.revenue_attributed)}
                        </td>
                        <td className="py-2 text-right font-mono">{fmtInr(st.average_ticket)}</td>
                        <td className="py-2 text-right font-semibold">{st.utilisation_pct}%</td>
                        <td className="py-2 text-right">{st.repeat_rate_pct}%</td>
                        <td className="py-2 text-right font-mono font-bold text-primary">
                          {fmtInr(st.net_commission)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* TAB 6: CUSTOMER TRENDS */}
      {!loading && activeTab === "customers" && customerTrends && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatCard
              title="Unique Visiting Clients"
              value={customerTrends.unique_visiting_customers}
              change={`${customerTrends.returning_visiting_customers} returning (${customerTrends.repeat_visitor_share_pct}%)`}
              trend="up"
              period={`${customerTrends.new_visiting_customers} first-time visitors`}
              icon={<Users className="w-4 h-4" />}
            />
            <StatCard
              title="New Profiles Created"
              value={customerTrends.new_profiles_created}
              change={`Total DB: ${customerTrends.total_org_customers}`}
              trend="neutral"
              period="Within selected range"
              icon={<TrendingUp className="w-4 h-4" />}
            />
            <StatCard
              title="WhatsApp Opt-In Rate"
              value={`${customerTrends.whatsapp_opt_in_rate_pct}%`}
              change={`${customerTrends.whatsapp_opt_in_count} opted in`}
              trend="up"
              period="Organization directory"
              icon={<CheckCircle2 className="w-4 h-4" />}
            />
            <StatCard
              title="Marketing Consent Rate"
              value={`${customerTrends.marketing_opt_in_rate_pct}%`}
              change={`${customerTrends.marketing_opt_in_count} active opt-ins`}
              trend="neutral"
              period="Respecting opt-outs"
              icon={<ShieldCheck className="w-4 h-4" />}
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Acquisition Sources</CardTitle>
                <CardDescription className="text-xs">
                  Profile origin across all {customerTrends.total_org_customers} clients.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                {customerTrends.acquisition_sources.map((src) => (
                  <div key={src.source} className="space-y-1">
                    <div className="flex justify-between">
                      <span className="font-semibold capitalize">{src.source}</span>
                      <span className="font-mono">
                        {src.profiles_count} ({src.share_pct}%)
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-muted overflow-hidden">
                      <div
                        className="h-full bg-primary rounded-full"
                        style={{ width: `${Math.min(100, src.share_pct)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="text-sm">Top Clients by Completed Spend</CardTitle>
                <CardDescription className="text-xs">
                  Recognized spend and completed visits during selected period.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {customerTrends.top_customers.length === 0 ? (
                  <EmptyState
                    title="No completed customer visits"
                    description="No completed appointments fell in this period."
                  />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="border-b border-border text-left text-muted-foreground">
                          <th className="py-2 font-semibold">Client</th>
                          <th className="py-2 font-semibold">Phone</th>
                          <th className="py-2 font-semibold text-right">Completed Visits</th>
                          <th className="py-2 font-semibold text-right">Recognized Spend</th>
                        </tr>
                      </thead>
                      <tbody>
                        {customerTrends.top_customers.map((c) => (
                          <tr key={c.customer_id} className="border-b border-border/50">
                            <td className="py-2 font-semibold">{c.full_name}</td>
                            <td className="py-2 font-mono text-muted-foreground">{c.phone_e164}</td>
                            <td className="py-2 text-right">{c.completed_visits}</td>
                            <td className="py-2 text-right font-mono font-bold">
                              {fmtInr(c.recognized_spend)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
