"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { Dialog } from "@/components/ui/dialog";
import {
  BadgePercent,
  CheckCircle2,
  AlertCircle,
  Download,
  Plus,
  RefreshCw,
  TrendingUp,
  Sliders,
  DollarSign,
  Check,
  Banknote,
  Edit3,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

interface CommissionRuleItem {
  id: string;
  branch_id?: string | null;
  staff_id?: string | null;
  staff_name?: string | null;
  service_id?: string | null;
  service_name?: string | null;
  name: string;
  description?: string | null;
  rule_type: "percent_of_service" | "fixed_per_service";
  rate_or_amount: string | number;
  applies_after_discount: boolean;
  exclude_wallet_portion: boolean;
  min_service_price?: string | number | null;
  is_active: boolean;
}

interface CommissionEntryItem {
  id: string;
  staff_id: string;
  staff_name?: string | null;
  appointment_id?: string | null;
  entry_type: "accrual" | "reversal" | "adjustment";
  status: string;
  rule_name_snapshot: string;
  rule_type_snapshot: string;
  rate_snapshot: string | number;
  gross_service_amount: string | number;
  discount_share: string | number;
  wallet_share: string | number;
  eligible_base_amount: string | number;
  commission_amount: string | number;
  calculation_notes?: string | null;
  period_month: string;
  payout_date?: string | null;
  payout_reference?: string | null;
  created_at: string;
}

interface CommissionSummaryItem {
  staff_id: string;
  staff_name: string;
  entries_count: number;
  accrued_amount: string | number;
  approved_amount: string | number;
  paid_amount: string | number;
  reversed_amount: string | number;
  adjustment_amount: string | number;
  net_commission: string | number;
}

interface PerformanceItem {
  staff_id: string;
  staff_name: string;
  designation: string;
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

export default function CommissionsPerformancePage() {
  const { token, hasPermission } = useAuth();
  const { activeBranch } = useBranch();

  const canView = hasPermission("commissions.view", activeBranch?.id);
  const canManage = hasPermission("commissions.manage", activeBranch?.id);

  const currentMonth = new Date().toISOString().slice(0, 7);
  const todayStr = new Date().toISOString().slice(0, 10);
  const thirtyDaysAgoStr = new Date(Date.now() - 29 * 86400000).toISOString().slice(0, 10);

  const [activeTab, setActiveTab] = useState<"ledger" | "rules" | "performance">("ledger");
  const [statusMsg, setStatusMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [payoutModalCommId, setPayoutModalCommId] = useState<string | null>(null);
  const [payoutRefInput, setPayoutRefInput] = useState("");

  const [periodMonth, setPeriodMonth] = useState(currentMonth);
  const [statusFilter, setStatusFilter] = useState("");
  const [fromDate, setFromDate] = useState(thirtyDaysAgoStr);
  const [toDate, setToDate] = useState(todayStr);

  const [rules, setRules] = useState<CommissionRuleItem[]>([]);
  const [commissions, setCommissions] = useState<CommissionEntryItem[]>([]);
  const [summaries, setSummaries] = useState<CommissionSummaryItem[]>([]);
  const [performance, setPerformance] = useState<PerformanceItem[]>([]);
  const [staffOptions, setStaffOptions] = useState<any[]>([]);
  const [serviceOptions, setServiceOptions] = useState<any[]>([]);

  // New Rule Form
  const [ruleName, setRuleName] = useState("");
  const [ruleType, setRuleType] = useState<"percent_of_service" | "fixed_per_service">("percent_of_service");
  const [ruleRate, setRuleRate] = useState("15");
  const [ruleStaffId, setRuleStaffId] = useState("");
  const [ruleServiceId, setRuleServiceId] = useState("");
  const [appliesAfterDiscount, setAppliesAfterDiscount] = useState(true);
  const [excludeWallet, setExcludeWallet] = useState(false);
  const [minServicePrice, setMinServicePrice] = useState("");

  // Manual Adjustment Form
  const [adjStaffId, setAdjStaffId] = useState("");
  const [adjAmount, setAdjAmount] = useState("");
  const [adjReason, setAdjReason] = useState("");

  const extractErr = async (res: Response, fallback: string) => {
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") return body.detail;
      if (body?.detail?.message) return body.detail.message;
      if (Array.isArray(body?.detail)) return body.detail.map((d: any) => d.msg).join(", ");
    } catch {
      // ignore
    }
    return fallback;
  };

  const loadAll = useCallback(async () => {
    if (!token || !canView) return;
    const branchQs = activeBranch?.id ? `branch_id=${activeBranch.id}` : "";
    const monthQs = periodMonth ? `period_month=${periodMonth}` : "";
    const statusQs = statusFilter ? `status=${statusFilter}` : "";
    const commQuery = [branchQs, monthQs, statusQs].filter(Boolean).join("&");
    const sumQuery = [branchQs, monthQs].filter(Boolean).join("&");
    const perfQuery = [branchQs, `from_date=${fromDate}`, `to_date=${toDate}`].filter(Boolean).join("&");

    try {
      const requests: Promise<Response>[] = [
        fetch(`${API_BASE_URL}/commission-rules${branchQs ? `?${branchQs}&include_inactive=true` : "?include_inactive=true"}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/commissions${commQuery ? `?${commQuery}` : ""}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/commissions/summary${sumQuery ? `?${sumQuery}` : ""}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/reports/staff-performance?${perfQuery}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ];
      if (canManage && activeBranch?.id) {
        requests.push(
          fetch(`${API_BASE_URL}/branches/${activeBranch.id}/staff`, { headers: { Authorization: `Bearer ${token}` } }),
          fetch(`${API_BASE_URL}/services`, { headers: { Authorization: `Bearer ${token}` } })
        );
      }

      const [rRes, cRes, sRes, pRes, stRes, svRes] = await Promise.all(requests);
      if (rRes.ok) setRules(await rRes.json());
      if (cRes.ok) setCommissions(await cRes.json());
      if (sRes.ok) setSummaries(await sRes.json());
      if (pRes.ok) setPerformance(await pRes.json());
      if (stRes?.ok) {
        const stData = await stRes.json();
        setStaffOptions(stData);
        if (!adjStaffId && stData.length > 0) setAdjStaffId(stData[0].id);
      }
      if (svRes?.ok) setServiceOptions(await svRes.json());
    } catch {
      setStatusMsg({ type: "error", text: "Failed to load commission and performance data." });
    }
  }, [token, canView, canManage, activeBranch?.id, periodMonth, statusFilter, fromDate, toDate, adjStaffId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !ruleName.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/commission-rules`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          staff_id: ruleStaffId || null,
          service_id: ruleServiceId || null,
          name: ruleName.trim(),
          rule_type: ruleType,
          rate_or_amount: Number(ruleRate),
          applies_after_discount: appliesAfterDiscount,
          exclude_wallet_portion: excludeWallet,
          min_service_price: minServicePrice ? Number(minServicePrice) : null,
          is_active: true,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to create commission rule."));
      setRuleName("");
      setStatusMsg({ type: "success", text: "Created commission calculation rule." });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleToggleRule = async (rule: CommissionRuleItem) => {
    if (!token) return;
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/commission-rules/${rule.id}`, {
        method: "PATCH",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !rule.is_active }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to update rule."));
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCreateAdjustment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !adjStaffId || !adjAmount || !adjReason.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/commissions/adjustments`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          staff_id: adjStaffId,
          amount: Number(adjAmount),
          period_month: periodMonth || null,
          reason: adjReason.trim(),
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Adjustment creation failed."));
      setAdjAmount("");
      setAdjReason("");
      setStatusMsg({ type: "success", text: "Recorded auditable manual commission adjustment." });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateCommissionStatus = async (
    commId: string,
    nextStatus: "approved" | "paid",
    explicitPayoutRef?: string
  ) => {
    if (!token) return;
    if (nextStatus === "paid" && explicitPayoutRef === undefined) {
      setPayoutRefInput("");
      setPayoutModalCommId(commId);
      return;
    }
    const payoutRef = explicitPayoutRef?.trim() || undefined;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/commissions/${commId}/status`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          status: nextStatus,
          payout_date: nextStatus === "paid" ? todayStr : undefined,
          payout_reference: payoutRef,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, `Failed to mark ${nextStatus}.`));
      setStatusMsg({ type: "success", text: `Commission entry marked ${nextStatus}.` });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleExportCsv = async () => {
    if (!token) return;
    try {
      const qs = [activeBranch?.id ? `branch_id=${activeBranch.id}` : "", periodMonth ? `period_month=${periodMonth}` : ""]
        .filter(Boolean)
        .join("&");
      const res = await fetch(`${API_BASE_URL}/commissions/export${qs ? `?${qs}` : ""}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("CSV export failed.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `commissions-${periodMonth || "all"}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    }
  };

  if (!canView) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        You need <code>commissions.view</code> permission to view commission records and staff performance.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Staff Commissions & Performance Reports
          </h1>
          <p className="text-sm text-muted-foreground">
            {canManage
              ? "Configure commission rules, audit accruals/reversals/adjustments, approve payouts, and inspect staff KPIs."
              : "Self-service statement of your earned commissions, reversals, adjustments, and personal service metrics."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="month"
            value={periodMonth}
            onChange={(e) => setPeriodMonth(e.target.value)}
            className="px-3 py-1.5 rounded-lg border border-border bg-card"
          />
          <button
            type="button"
            onClick={handleExportCsv}
            className="px-3 py-1.5 rounded-lg border border-border bg-card hover:bg-muted font-semibold flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5" /> Export CSV
          </button>
          <button type="button" onClick={loadAll} className="p-2 rounded-lg border border-border bg-card hover:bg-muted">
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {statusMsg && (
        <div
          className={`flex items-center gap-2.5 px-4 py-3 rounded-xl text-xs font-medium border ${
            statusMsg.type === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : "bg-red-50 border-red-200 text-red-800"
          }`}
        >
          {statusMsg.type === "success" ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertCircle className="w-4 h-4 shrink-0" />}
          <span>{statusMsg.text}</span>
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-border pb-2">
        {[
          { key: "ledger", label: "Commission Ledger & Payroll", icon: DollarSign },
          { key: "performance", label: "Staff Performance & Utilisation", icon: TrendingUp },
          ...(canManage ? [{ key: "rules", label: "Commission Rules & Policy", icon: Sliders }] : []),
        ].map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setActiveTab(t.key as any)}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
                active
                  ? "bg-primary text-primary-foreground shadow-sm"
                  : "bg-card text-muted-foreground hover:text-foreground border border-border"
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {activeTab === "ledger" && (
        <div className="space-y-6 text-xs">
          {summaries.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {summaries.map((s) => (
                <div key={s.staff_id} className="p-4 rounded-2xl border border-border bg-card space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-sm text-foreground">{s.staff_name}</span>
                    <span className="font-bold text-primary text-sm">Net: ₹{s.net_commission}</span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-[11px] text-muted-foreground">
                    <div>Accrued: ₹{s.accrued_amount}</div>
                    <div>Approved: ₹{s.approved_amount}</div>
                    <div>Paid: ₹{s.paid_amount}</div>
                    <div>Reversals: ₹{s.reversed_amount}</div>
                    <div>Adjustments: ₹{s.adjustment_amount}</div>
                    <div>Entries: {s.entries_count}</div>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {canManage && (
              <form onSubmit={handleCreateAdjustment} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
                <h3 className="font-semibold text-sm text-foreground flex items-center gap-1.5">
                  <Edit3 className="w-4 h-4 text-primary" /> Record Commission Adjustment
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  Historic commission calculations are immutable. Corrections create separate audited adjustment entries.
                </p>
                <select
                  value={adjStaffId}
                  onChange={(e) => setAdjStaffId(e.target.value)}
                  required
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                >
                  <option value="">Select staff member...</option>
                  {staffOptions.map((st: any) => (
                    <option key={st.id} value={st.id}>
                      {st.display_name}
                    </option>
                  ))}
                </select>
                <input
                  type="number"
                  step="0.01"
                  value={adjAmount}
                  onChange={(e) => setAdjAmount(e.target.value)}
                  placeholder="Signed amount (e.g. 250 or -150)"
                  required
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                />
                <input
                  type="text"
                  value={adjReason}
                  onChange={(e) => setAdjReason(e.target.value)}
                  placeholder="Mandatory audit reason"
                  required
                  minLength={3}
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                />
                <button type="submit" disabled={busy} className="w-full py-2 rounded-xl bg-primary text-primary-foreground font-semibold">
                  Create Adjustment Entry
                </button>
              </form>
            )}

            <div className={`${canManage ? "lg:col-span-2" : "lg:col-span-3"} p-5 rounded-2xl border border-border bg-card space-y-3`}>
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-sm text-foreground">Commission Entries ({commissions.length})</h3>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="px-3 py-1.5 rounded-lg border border-border bg-background"
                >
                  <option value="">All Statuses</option>
                  <option value="accrued">Accrued</option>
                  <option value="approved">Approved</option>
                  <option value="paid">Paid</option>
                  <option value="reversed">Reversed</option>
                </select>
              </div>
              {commissions.length === 0 ? (
                <p className="text-muted-foreground">No commission records match the selected filters.</p>
              ) : (
                <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
                  {commissions.map((c) => (
                    <div key={c.id} className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-foreground">{c.staff_name || "Stylist"}</span>
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase bg-muted">
                            {c.entry_type}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase border ${
                              c.status === "paid"
                                ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                                : c.status === "approved"
                                ? "bg-blue-50 text-blue-800 border-blue-200"
                                : c.status === "reversed"
                                ? "bg-red-50 text-red-800 border-red-200"
                                : "bg-amber-50 text-amber-800 border-amber-200"
                            }`}
                          >
                            {c.status}
                          </span>
                        </div>
                        <p className="text-[11px] text-muted-foreground">
                          Rule: <strong>{c.rule_name_snapshot}</strong> • Gross ₹{c.gross_service_amount} • Disc -₹{c.discount_share} • Wallet ₹{c.wallet_share} • Base ₹{c.eligible_base_amount}
                        </p>
                        {c.calculation_notes && <p className="text-[11px] text-muted-foreground">{c.calculation_notes}</p>}
                        {c.payout_reference && (
                          <p className="text-[11px] text-emerald-700 font-medium">
                            Paid {c.payout_date} (Ref: {c.payout_reference})
                          </p>
                        )}
                      </div>

                      <div className="flex items-center gap-2">
                        <span className={`text-sm font-bold ${Number(c.commission_amount) < 0 ? "text-red-700" : "text-foreground"}`}>
                          {Number(c.commission_amount) < 0 ? `-₹${Math.abs(Number(c.commission_amount)).toFixed(2)}` : `₹${c.commission_amount}`}
                        </span>
                        {canManage && c.status === "accrued" && (
                          <button
                            type="button"
                            onClick={() => handleUpdateCommissionStatus(c.id, "approved")}
                            className="px-2.5 py-1 rounded-lg border border-blue-200 bg-blue-50 text-blue-800 font-semibold flex items-center gap-1"
                          >
                            <Check className="w-3 h-3" /> Approve
                          </button>
                        )}
                        {canManage && c.status === "approved" && (
                          <button
                            type="button"
                            onClick={() => handleUpdateCommissionStatus(c.id, "paid")}
                            className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold flex items-center gap-1"
                          >
                            <Banknote className="w-3 h-3" /> Mark Paid
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {activeTab === "performance" && (
        <div className="p-5 rounded-2xl border border-border bg-card space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-sm text-foreground">Staff Performance & Utilisation Breakdown</h3>
            <div className="flex items-center gap-2">
              <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="px-2.5 py-1.5 rounded-lg border border-border bg-background" />
              <span>to</span>
              <input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="px-2.5 py-1.5 rounded-lg border border-border bg-background" />
            </div>
          </div>
          {performance.length === 0 ? (
            <p className="text-muted-foreground">No active staff metrics found for this filter.</p>
          ) : (
            <div className="overflow-x-auto border border-border rounded-xl">
              <table className="w-full text-left">
                <thead className="bg-muted/50 text-[11px] uppercase text-muted-foreground">
                  <tr>
                    <th className="p-3">Staff</th>
                    <th className="p-3">Visits</th>
                    <th className="p-3">Net Revenue</th>
                    <th className="p-3">Avg Ticket</th>
                    <th className="p-3">Utilisation</th>
                    <th className="p-3">Cancel/NS Rate</th>
                    <th className="p-3">60d Repeat</th>
                    <th className="p-3">Net Commission</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {performance.map((p) => (
                    <tr key={p.staff_id}>
                      <td className="p-3">
                        <p className="font-semibold text-foreground">{p.staff_name}</p>
                        <p className="text-[11px] text-muted-foreground">{p.designation}</p>
                      </td>
                      <td className="p-3">{p.completed_appointments} ({p.completed_service_lines} lines)</td>
                      <td className="p-3 font-semibold">₹{p.revenue_attributed}</td>
                      <td className="p-3">₹{p.average_ticket}</td>
                      <td className="p-3">{p.utilisation_pct}% ({p.booked_minutes}/{p.scheduled_minutes}m)</td>
                      <td className="p-3">{p.cancellation_noshow_rate_pct}%</td>
                      <td className="p-3">{p.repeat_rate_pct}% ({p.repeat_customers_count})</td>
                      <td className="p-3 font-bold text-primary">₹{p.net_commission}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {activeTab === "rules" && canManage && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <form onSubmit={handleCreateRule} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
            <h3 className="font-semibold text-sm text-foreground">Create Commission Rule</h3>
            <input
              type="text"
              value={ruleName}
              onChange={(e) => setRuleName(e.target.value)}
              placeholder="Rule Name (e.g. Senior Stylist 20%)"
              required
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={ruleType}
                onChange={(e) => setRuleType(e.target.value as any)}
                className="px-2.5 py-2 rounded-lg border border-border bg-background"
              >
                <option value="percent_of_service">% of Service</option>
                <option value="fixed_per_service">Fixed ₹ / Service</option>
              </select>
              <input
                type="number"
                step="0.01"
                min="0"
                value={ruleRate}
                onChange={(e) => setRuleRate(e.target.value)}
                required
                className="px-2.5 py-2 rounded-lg border border-border bg-background"
              />
            </div>
            <select
              value={ruleStaffId}
              onChange={(e) => setRuleStaffId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            >
              <option value="">All Staff in Scope</option>
              {staffOptions.map((st: any) => (
                <option key={st.id} value={st.id}>
                  Staff: {st.display_name}
                </option>
              ))}
            </select>
            <select
              value={ruleServiceId}
              onChange={(e) => setRuleServiceId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            >
              <option value="">All Services</option>
              {serviceOptions.map((sv: any) => (
                <option key={sv.id} value={sv.id}>
                  Service: {sv.name}
                </option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              min="0"
              value={minServicePrice}
              onChange={(e) => setMinServicePrice(e.target.value)}
              placeholder="Optional min eligible price (₹)"
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            />
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={appliesAfterDiscount} onChange={(e) => setAppliesAfterDiscount(e.target.checked)} />
              <span>Calculate after proportional discount deduction</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={excludeWallet} onChange={(e) => setExcludeWallet(e.target.checked)} />
              <span>Exclude wallet-redeemed portion from eligible base</span>
            </label>
            <button type="submit" disabled={busy} className="w-full py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold flex items-center justify-center gap-1.5">
              <Plus className="w-3.5 h-3.5" /> Create Rule
            </button>
          </form>

          <div className="lg:col-span-2 space-y-4">
            <div className="p-4 rounded-xl border border-border bg-muted/30 space-y-1 text-[11px] text-muted-foreground">
              <strong className="text-foreground block">Approved Commission Business Rules:</strong>
              <div>1. Precedence: Staff+Service &gt; Staff Default &gt; Service Default &gt; Branch Default &gt; Org Default.</div>
              <div>2. Eligibility: Accrues once per completed service line once appointment balance is settled.</div>
              <div>3. Cancellations &amp; Refunds: Pre-completion cancellations never accrue; full/partial refunds create negative reversal entries without altering historic snapshots.</div>
            </div>
            <div className="space-y-2.5">
              {rules.map((r) => (
                <div key={r.id} className="p-4 rounded-2xl border border-border bg-card flex items-center justify-between">
                  <div>
                    <p className="font-semibold text-foreground">
                      {r.name} • {r.rule_type === "percent_of_service" ? `${r.rate_or_amount}%` : `₹${r.rate_or_amount}`}
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      {r.staff_name || "All Staff"} • {r.service_name || "All Services"} • After Disc: {r.applies_after_discount ? "Yes" : "No"} • Exclude Wallet: {r.exclude_wallet_portion ? "Yes" : "No"}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleToggleRule(r)}
                    className={`px-3 py-1 rounded-lg border font-semibold ${
                      r.is_active ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-border bg-muted text-muted-foreground"
                    }`}
                  >
                    {r.is_active ? "Active" : "Inactive"}
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      <Dialog
        isOpen={Boolean(payoutModalCommId)}
        onClose={() => setPayoutModalCommId(null)}
        title="Confirm Commission Payout"
        description="Optionally enter a payroll or bank transfer reference before marking paid."
      >
        <div className="space-y-4">
          <input
            type="text"
            value={payoutRefInput}
            onChange={(e) => setPayoutRefInput(e.target.value)}
            placeholder="e.g. NEFT-123 / Cash Payroll"
            className="w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setPayoutModalCommId(null)}
              className="px-3 py-2 rounded-xl border border-border text-xs font-semibold text-foreground"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                const targetId = payoutModalCommId;
                const refVal = payoutRefInput;
                setPayoutModalCommId(null);
                if (targetId) {
                  await handleUpdateCommissionStatus(targetId, "paid", refVal);
                }
              }}
              className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
            >
              Confirm Mark Paid
            </button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
