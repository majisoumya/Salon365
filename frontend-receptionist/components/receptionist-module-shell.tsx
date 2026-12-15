"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  usePortalAuth,
} from "@salon360/portal-shared";
import { AlertTriangle, Lock, RefreshCw, Search } from "lucide-react";

interface ReceptionistModuleShellProps {
  title: string;
  description: string;
  requiredPermission: string;
  endpoint?: string;
  searchPlaceholder?: string;
  emptyLabel?: string;
}

export function ReceptionistModuleShell({
  title,
  description,
  requiredPermission,
  endpoint,
  searchPlaceholder,
  emptyLabel = "No records found for this branch.",
}: ReceptionistModuleShellProps) {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const permitted = hasPermission(requiredPermission, branchId);

  const [items, setItems] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(Boolean(endpoint));
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!endpoint || !permitted || !branchId) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const sep = endpoint.includes("?") ? "&" : "?";
      const searchParam = search.trim() ? `&search=${encodeURIComponent(search.trim())}` : "";
      const res = await apiFetch(`${endpoint}${sep}branch_id=${branchId}${searchParam}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || `Request failed (${res.status})`);
      }
      const data = await res.json();
      setItems(Array.isArray(data) ? data : data?.items || []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load data.");
    } finally {
      setIsLoading(false);
    }
  }, [endpoint, permitted, branchId, search, apiFetch]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!permitted) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600 max-w-md mx-auto">
          You do not have the <code>{requiredPermission}</code> permission required to view{" "}
          <span className="font-semibold">{title}</span> at{" "}
          <span className="font-semibold">{activeBranch?.name || "this branch"}</span>.
        </p>
      </PortalCard>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-xl font-bold text-slate-900">{title}</h1>
            <PortalBadge variant="primary">{activeBranch?.name || "Front Desk"}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">{description}</p>
        </div>
        {endpoint && (
          <PortalButton variant="outline" onClick={loadData} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
        )}
      </div>

      {endpoint && searchPlaceholder && (
        <div className="relative max-w-sm">
          <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
          <PortalInput
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={searchPlaceholder}
            className="pl-8"
          />
        </div>
      )}

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-800">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={loadData}>
            Retry
          </PortalButton>
        </PortalCard>
      )}

      {isLoading ? (
        <PortalCard className="p-8 text-center text-xs text-slate-500 animate-pulse">
          Loading {title.toLowerCase()}...
        </PortalCard>
      ) : endpoint ? (
        items.length === 0 ? (
          <PortalCard className="p-8 text-center text-xs text-slate-500">{emptyLabel}</PortalCard>
        ) : (
          <PortalCard className="p-5 space-y-2.5">
            {items.map((item, idx) => (
              <div
                key={item.id || idx}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-xl border border-slate-200 bg-slate-50/50 text-xs"
              >
                <div className="space-y-0.5">
                  <p className="font-bold text-slate-900">
                    {item.customer_name || item.full_name || item.booking_reference || item.id}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {item.phone || item.service_name || item.payment_method || item.email || ""}
                    {item.amount ? ` · ₹${item.amount}` : ""}
                  </p>
                </div>
                <PortalBadge variant={item.status === "completed" || item.status === "paid" ? "success" : "primary"}>
                  {String(item.status || "active").replace("_", " ")}
                </PortalBadge>
              </div>
            ))}
          </PortalCard>
        )
      ) : (
        <PortalCard className="p-6 text-xs text-slate-600 space-y-1.5">
          <p className="font-bold text-slate-900">
            Authorized Front-Desk Module ({activeBranch?.name})
          </p>
          <p>
            Access verified via <code>{requiredPermission}</code>.
          </p>
        </PortalCard>
      )}
    </div>
  );
}
