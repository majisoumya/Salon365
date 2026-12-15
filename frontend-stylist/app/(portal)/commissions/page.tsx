"use client";

import React, { useCallback, useEffect, useState } from "react";
import { PortalBadge, PortalButton, PortalCard, usePortalAuth } from "@salon360/portal-shared";
import { AlertTriangle, Award, Lock, RefreshCw } from "lucide-react";

interface CommissionSummaryItem {
  staff_id: string;
  staff_name?: string;
  total_earned?: string | number;
  pending_payout?: string | number;
  paid_amount?: string | number;
  services_count?: number;
}

export default function StylistCommissionsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canView = hasPermission("commissions.view", branchId);

  const [summaries, setSummaries] = useState<CommissionSummaryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadCommissions = useCallback(async () => {
    if (!branchId || !canView) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch(`/commissions/summary?branch_id=${branchId}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || `Failed (${res.status})`);
      }
      setSummaries(await res.json());
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load your commissions.");
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canView, apiFetch]);

  useEffect(() => {
    loadCommissions();
  }, [loadCommissions]);

  if (!canView) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Your account does not currently have <code>commissions.view</code> permission.
        </p>
      </PortalCard>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
              <Award className="w-5 h-5 text-rose-600" />
              My Commissions
            </h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Personal service commission summary (scoped strictly to your own profile).
          </p>
        </div>
        <PortalButton variant="outline" onClick={loadCommissions} disabled={isLoading}>
          <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${isLoading ? "animate-spin" : ""}`} />
          Refresh
        </PortalButton>
      </div>

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-800">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={loadCommissions}>
            Retry
          </PortalButton>
        </PortalCard>
      )}

      {isLoading ? (
        <PortalCard className="p-8 text-center text-xs text-slate-500 animate-pulse">
          Loading your commission summary...
        </PortalCard>
      ) : summaries.length === 0 ? (
        <PortalCard className="p-8 text-center text-xs text-slate-500">
          No commission records accrued yet.
        </PortalCard>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {summaries.map((s) => (
            <PortalCard key={s.staff_id} className="p-5 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-sm text-slate-900">{s.staff_name || "My Earnings"}</span>
                <PortalBadge variant="success">{s.services_count ?? 0} services</PortalBadge>
              </div>
              <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-100">
                <div>
                  <p className="text-[11px] text-slate-400">Total Earned</p>
                  <p className="font-bold text-slate-900">₹{s.total_earned ?? 0}</p>
                </div>
                <div>
                  <p className="text-[11px] text-slate-400">Pending</p>
                  <p className="font-bold text-amber-700">₹{s.pending_payout ?? 0}</p>
                </div>
                <div>
                  <p className="text-[11px] text-slate-400">Paid</p>
                  <p className="font-bold text-emerald-700">₹{s.paid_amount ?? 0}</p>
                </div>
              </div>
            </PortalCard>
          ))}
        </div>
      )}
    </div>
  );
}
