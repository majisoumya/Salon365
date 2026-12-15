"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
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
  BadgePercent,
  Banknote,
  Check,
  CheckCircle2,
  Download,
  Lock,
  RefreshCw,
  Search,
} from "lucide-react";

interface CommissionEntry {
  id: string;
  staff_id: string;
  staff_name?: string | null;
  entry_type: string;
  status: string;
  rule_name_snapshot: string;
  eligible_base_amount: string | number;
  commission_amount: string | number;
  period_month: string;
  created_at: string;
}

interface CommissionSummary {
  staff_id: string;
  staff_name: string;
  entries_count: number;
  accrued_amount: string | number;
  approved_amount: string | number;
  paid_amount: string | number;
  net_commission: string | number;
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function BranchCommissionsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canView = hasPermission("commissions.view", branchId);
  const canManage = hasPermission("commissions.manage", branchId);

  const [entries, setEntries] = useState<CommissionEntry[]>([]);
  const [summaries, setSummaries] = useState<CommissionSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    if (!branchId || !canView) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const qs = new URLSearchParams({ branch_id: branchId });
      if (statusFilter !== "all") qs.set("status", statusFilter);
      const [eRes, sRes] = await Promise.all([
        apiFetch(`/commissions?${qs.toString()}`),
        apiFetch(`/commissions/summary?branch_id=${branchId}`),
      ]);
      if (eRes.ok) setEntries(await eRes.json());
      if (sRes.ok) setSummaries(await sRes.json());
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canView, statusFilter, apiFetch]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const totals = useMemo(() => {
    return summaries.reduce(
      (acc, s) => ({
        net: acc.net + Number(s.net_commission || 0),
        accrued: acc.accrued + Number(s.accrued_amount || 0),
        approved: acc.approved + Number(s.approved_amount || 0),
        paid: acc.paid + Number(s.paid_amount || 0),
      }),
      { net: 0, accrued: 0, approved: 0, paid: 0 }
    );
  }, [summaries]);

  const filteredEntries = useMemo(() => {
    if (!search.trim()) return entries;
    const q = search.toLowerCase();
    return entries.filter(
      (e) =>
        (e.staff_name || "").toLowerCase().includes(q) ||
        e.rule_name_snapshot.toLowerCase().includes(q) ||
        e.period_month.includes(q)
    );
  }, [entries, search]);

  if (!canView) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>commissions.view</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const updateStatus = async (id: string, nextStatus: "approved" | "paid") => {
    if (!canManage) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/commissions/${id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          status: nextStatus,
          reason: `Updated by Branch Manager (${activeBranch?.name})`,
        }),
      });
      if (res.ok) {
        await loadData();
        setMsg({ type: "success", text: `Commission entry marked ${nextStatus}.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Status update failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleExport = async () => {
    if (!branchId) return;
    const res = await apiFetch(`/commissions/export?branch_id=${branchId}`);
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `commissions-${activeBranch?.code || "branch"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Staff Commissions"
        description="Review stylist commission accruals, staff-wise payouts, and export branch commission ledgers."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <>
            <PortalButton variant="outline" onClick={handleExport}>
              <Download className="w-3.5 h-3.5" />
              Export CSV
            </PortalButton>
            <PortalButton variant="outline" onClick={loadData} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
          </>
        }
      />

      {msg && (
        <div
          className={`p-3.5 rounded-xl text-xs font-medium border ${
            msg.type === "success"
              ? "bg-emerald-50 text-emerald-800 border-emerald-200"
              : "bg-rose-50 text-rose-800 border-rose-200"
          }`}
        >
          {msg.text}
        </div>
      )}

      {isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <PortalStatCard
            title="Net Commission"
            value={fmtInr(totals.net)}
            period="Total net across staff"
            icon={<BadgePercent className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Pending Approval"
            value={fmtInr(totals.accrued)}
            period="Accrued from completed services"
            icon={<CheckCircle2 className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Approved"
            value={fmtInr(totals.approved)}
            period="Ready for payout"
            icon={<Check className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Paid Out"
            value={fmtInr(totals.paid)}
            trend="up"
            change="Settled"
            period="Completed payouts"
            icon={<Banknote className="w-4 h-4" />}
          />
        </div>
      )}

      {summaries.length > 0 && (
        <PortalCard className="p-5 space-y-3">
          <h2 className="text-sm font-bold text-foreground">Staff-Wise Summary</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {summaries.map((s) => (
              <div key={s.staff_id} className="p-3.5 rounded-xl border border-border bg-muted/40 text-xs space-y-1">
                <div className="flex justify-between font-bold text-foreground">
                  <span>{s.staff_name}</span>
                  <span>{fmtInr(s.net_commission)}</span>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  {s.entries_count} entries · Accrued: {fmtInr(s.accrued_amount)} · Paid: {fmtInr(s.paid_amount)}
                </p>
              </div>
            ))}
          </div>
        </PortalCard>
      )}

      <PortalCard className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
          <PortalInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search stylist or rule..."
            className="pl-8 py-2 text-xs"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground"
        >
          <option value="all">All Statuses</option>
          <option value="accrued">Accrued</option>
          <option value="approved">Approved</option>
          <option value="paid">Paid</option>
          <option value="voided">Voided</option>
        </select>
      </PortalCard>

      <PortalCard className="p-5 space-y-2.5">
        {isLoading ? (
          <p className="text-xs text-muted-foreground py-8 text-center">Loading commission ledger...</p>
        ) : filteredEntries.length === 0 ? (
          <p className="text-xs text-muted-foreground py-8 text-center">
            No commission records logged for this branch yet.
          </p>
        ) : (
          filteredEntries.map((e) => (
            <div
              key={e.id}
              className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-muted/40 text-xs"
            >
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-foreground">
                    {e.staff_name || "Stylist"} · {fmtInr(e.commission_amount)}
                  </span>
                  <PortalBadge variant={e.status === "paid" ? "success" : "primary"}>{e.status}</PortalBadge>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Rule: {e.rule_name_snapshot} · Base: {fmtInr(e.eligible_base_amount)} · Period: {e.period_month}
                </p>
              </div>
              {canManage && (
                <div className="flex items-center gap-2">
                  {e.status === "accrued" && (
                    <PortalButton variant="outline" disabled={isSaving} onClick={() => updateStatus(e.id, "approved")}>
                      Approve
                    </PortalButton>
                  )}
                  {e.status === "approved" && (
                    <PortalButton disabled={isSaving} onClick={() => updateStatus(e.id, "paid")}>
                      Mark Paid
                    </PortalButton>
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </PortalCard>
    </div>
  );
}
