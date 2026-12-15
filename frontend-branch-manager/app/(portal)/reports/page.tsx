"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  PortalPageHeader,
  PortalSkeletonCard,
  PortalStatCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  Ban,
  BarChart3,
  Calendar,
  CheckCircle2,
  Download,
  IndianRupee,
  Lock,
  RefreshCw,
  Scissors,
  Users,
} from "lucide-react";

function localDateISO(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function BranchReportsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canView = hasPermission("reports.view", branchId);
  const canFinance = hasPermission("reports.finance", branchId);

  const [days, setDays] = useState<1 | 7 | 30>(30);
  const [fromDate, setFromDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - 29);
    return localDateISO(d);
  });
  const [toDate, setToDate] = useState(() => localDateISO(new Date()));
  const [tab, setTab] = useState<"overview" | "staff" | "services" | "cancellations">("overview");

  const [overview, setOverview] = useState<any>(null);
  const [staffPerf, setStaffPerf] = useState<any[]>([]);
  const [servicesData, setServicesData] = useState<any>(null);
  const [cancellationsData, setCancellationsData] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(true);

  const applyPreset = (dCount: 1 | 7 | 30) => {
    setDays(dCount);
    const to = new Date();
    const from = new Date();
    from.setDate(from.getDate() - (dCount - 1));
    setFromDate(localDateISO(from));
    setToDate(localDateISO(to));
  };

  const loadReports = useCallback(async () => {
    if (!branchId || !canView) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const qs = new URLSearchParams({
        from_date: fromDate,
        to_date: toDate,
        branch_id: branchId,
      }).toString();

      const [ovRes, spRes, svRes, cxRes] = await Promise.all([
        apiFetch(`/reports/overview?${qs}`),
        apiFetch(`/reports/staff-performance?${qs}`),
        apiFetch(`/reports/services?${qs}`),
        apiFetch(`/reports/cancellations?${qs}`),
      ]);
      if (ovRes.ok) setOverview(await ovRes.json());
      if (spRes.ok) {
        const sp = await spRes.json();
        setStaffPerf(Array.isArray(sp) ? sp : sp?.items || []);
      }
      if (svRes.ok) setServicesData(await svRes.json());
      if (cxRes.ok) setCancellationsData(await cxRes.json());
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canView, fromDate, toDate, apiFetch]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  if (!canView) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>reports.view</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleExport = async (reportType: string) => {
    if (!branchId) return;
    const qs = new URLSearchParams({
      report_type: reportType,
      from_date: fromDate,
      to_date: toDate,
      branch_id: branchId,
    }).toString();
    const res = await apiFetch(`/reports/export?${qs}`);
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `branch-${reportType}-${fromDate}-to-${toDate}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const maxStaffCount = Math.max(1, ...staffPerf.map((s) => Number(s.completed_appointments || 0)));

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Branch Reports & Analytics"
        description="Live database metrics for bookings, revenue, service popularity, cancellations, and staff performance."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-border p-0.5 bg-muted/40">
              {([
                [1, "Today"],
                [7, "7D"],
                [30, "30D"],
              ] as const).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => applyPreset(val)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-semibold cursor-pointer ${
                    days === val ? "bg-card text-foreground shadow-sm" : "text-muted-foreground"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <PortalButton variant="outline" onClick={() => handleExport("overview")}>
              <Download className="w-3.5 h-3.5" />
              Export CSV
            </PortalButton>
            <PortalButton variant="outline" onClick={loadReports} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
          </div>
        }
      />

      <PortalCard className="p-4 flex flex-wrap items-center gap-3 text-xs">
        <span className="font-semibold text-muted-foreground">Date Range:</span>
        <PortalInput
          type="date"
          value={fromDate}
          onChange={(e) => setFromDate(e.target.value)}
          className="w-40 py-1.5 text-xs"
        />
        <span className="text-muted-foreground">to</span>
        <PortalInput
          type="date"
          value={toDate}
          onChange={(e) => setToDate(e.target.value)}
          className="w-40 py-1.5 text-xs"
        />
      </PortalCard>

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : overview ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalStatCard
            title="Valid Bookings"
            value={overview.appointments?.total_valid_bookings ?? 0}
            period={`Confirmed: ${overview.appointments?.confirmed_count ?? 0}`}
            icon={<Calendar className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Completion Rate"
            value={`${overview.appointments?.completion_rate_pct ?? 0}%`}
            trend="up"
            change={`${overview.appointments?.completed_count ?? 0} done`}
            period={`No-show: ${overview.appointments?.no_show_count ?? 0}`}
            icon={<CheckCircle2 className="w-4 h-4" />}
          />
          {canFinance && (
            <>
              <PortalStatCard
                title="Recognized Revenue"
                value={fmtInr(overview.revenue?.recognized_revenue)}
                period={`Booked: ${fmtInr(overview.revenue?.active_booked_revenue)}`}
                icon={<BarChart3 className="w-4 h-4" />}
              />
              <PortalStatCard
                title="Net Cash Collections"
                value={fmtInr(overview.revenue?.net_cash_collections)}
                period={`Refunds: ${fmtInr(overview.revenue?.refunds_processed)}`}
                icon={<IndianRupee className="w-4 h-4" />}
              />
            </>
          )}
        </div>
      ) : null}

      <div className="inline-flex rounded-xl border border-border p-1 bg-muted/40 flex-wrap">
        {[
          { id: "overview", label: "Staff Performance", icon: Users },
          { id: "services", label: "Services", icon: Scissors },
          { id: "cancellations", label: "Cancellations", icon: Ban },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as any)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 cursor-pointer ${
              tab === t.id ? "bg-card text-foreground shadow-sm" : "text-muted-foreground"
            }`}
          >
            <t.icon className="w-3.5 h-3.5" />
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <PortalCard className="p-5 space-y-3">
          <h2 className="text-sm font-bold text-foreground">Staff Performance ({fromDate} → {toDate})</h2>
          {staffPerf.length === 0 ? (
            <p className="text-xs text-muted-foreground py-6 text-center">No staff performance records for this period.</p>
          ) : (
            <div className="space-y-3">
              {staffPerf.map((s: any, idx: number) => {
                const count = Number(s.completed_appointments || 0);
                const pct = Math.round((count / maxStaffCount) * 100);
                return (
                  <div key={s.staff_id || idx} className="p-3 rounded-xl border border-border bg-muted/40 space-y-1.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-foreground">
                        {s.staff_name || "Stylist"} {s.designation ? `· ${s.designation}` : ""}
                      </span>
                      <span className="text-muted-foreground font-semibold">
                        {count} completed · {canFinance ? fmtInr(s.gross_revenue) : `${s.completed_service_lines ?? 0} lines`}
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-muted overflow-hidden">
                      <div className="h-full bg-primary rounded-full transition-all duration-500" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </PortalCard>
      )}

      {tab === "services" && (
        <PortalCard className="p-5 space-y-3">
          <h2 className="text-sm font-bold text-foreground">Top Branch Services</h2>
          {!servicesData?.items?.length ? (
            <p className="text-xs text-muted-foreground py-6 text-center">No service analytics for this period.</p>
          ) : (
            <div className="space-y-2">
              {servicesData.items.map((sv: any, idx: number) => (
                <div key={sv.service_id || idx} className="flex items-center justify-between p-3 rounded-xl border border-border bg-muted/40 text-xs">
                  <span className="font-bold text-foreground">{sv.service_name}</span>
                  <span className="text-muted-foreground">
                    {sv.bookings_count ?? 0} bookings {canFinance && sv.revenue !== undefined ? `· ${fmtInr(sv.revenue)}` : ""}
                  </span>
                </div>
              ))}
            </div>
          )}
        </PortalCard>
      )}

      {tab === "cancellations" && (
        <PortalCard className="p-5 space-y-3">
          <h2 className="text-sm font-bold text-foreground">Cancellations & No-Shows</h2>
          {!cancellationsData ? (
            <p className="text-xs text-muted-foreground py-6 text-center">No cancellation data for this period.</p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
              <div className="p-4 rounded-xl border border-border bg-muted/40">
                <p className="text-muted-foreground">Total Cancelled</p>
                <p className="text-xl font-bold text-foreground mt-1">{cancellationsData.cancelled_count ?? 0}</p>
              </div>
              <div className="p-4 rounded-xl border border-border bg-muted/40">
                <p className="text-muted-foreground">No-Shows</p>
                <p className="text-xl font-bold text-foreground mt-1">{cancellationsData.no_show_count ?? 0}</p>
              </div>
              <div className="p-4 rounded-xl border border-border bg-muted/40">
                <p className="text-muted-foreground">Wallet Credits Issued</p>
                <p className="text-xl font-bold text-foreground mt-1">{fmtInr(cancellationsData.wallet_credited_total ?? 0)}</p>
              </div>
            </div>
          )}
        </PortalCard>
      )}
    </div>
  );
}
