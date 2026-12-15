"use client";

import React, { useCallback, useEffect, useState } from "react";
import { PortalBadge, PortalButton, PortalCard, usePortalAuth } from "@salon360/portal-shared";
import { AlertTriangle, Lock, RefreshCw } from "lucide-react";

interface BranchModuleShellProps {
  title: string;
  description: string;
  requiredPermission: string;
  endpoint?: string;
  emptyLabel?: string;
  renderItems?: (items: any[]) => React.ReactNode;
}

export function BranchModuleShell({
  title,
  description,
  requiredPermission,
  endpoint,
  emptyLabel = "No records found for this branch.",
  renderItems,
}: BranchModuleShellProps) {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const permitted = hasPermission(requiredPermission, branchId);

  const [items, setItems] = useState<any[]>([]);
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
      const resolvedEndpoint = endpoint.replace("{branchId}", branchId);
      const separator = resolvedEndpoint.includes("?") ? "&" : "?";
      const res = await apiFetch(`${resolvedEndpoint}${separator}branch_id=${branchId}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || `Request failed (${res.status})`);
      }
      const data = await res.json();
      setItems(Array.isArray(data) ? data : data?.items ? data.items : data ? [data] : []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load branch module data.");
    } finally {
      setIsLoading(false);
    }
  }, [endpoint, permitted, branchId, apiFetch]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!permitted) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600 max-w-md mx-auto">
          You do not have the <code>{requiredPermission}</code> permission required to access{" "}
          <span className="font-semibold">{title}</span> for{" "}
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
            <PortalBadge variant="primary">{activeBranch?.name || "Branch Scope"}</PortalBadge>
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
          Loading {title.toLowerCase()} for {activeBranch?.name}...
        </PortalCard>
      ) : endpoint ? (
        items.length === 0 ? (
          <PortalCard className="p-8 text-center text-xs text-slate-500">{emptyLabel}</PortalCard>
        ) : (
          <PortalCard className="p-5 space-y-3">
            <div className="flex items-center justify-between text-xs text-slate-500 border-b border-slate-100 pb-2">
              <span>Live Branch Records</span>
              <PortalBadge variant="success">{items.length} loaded</PortalBadge>
            </div>
            {renderItems ? (
              renderItems(items)
            ) : (
              <div className="space-y-2">
                {items.slice(0, 15).map((item, idx) => (
                  <div
                    key={item.id || idx}
                    className="p-3 rounded-xl border border-slate-200 bg-slate-50/50 text-xs flex items-center justify-between gap-2"
                  >
                    <span className="font-semibold text-slate-900 truncate">
                      {item.full_name ||
                        item.display_name ||
                        item.name ||
                        item.booking_reference ||
                        item.customer_name ||
                        item.sku ||
                        item.id}
                    </span>
                    <PortalBadge variant="neutral">
                      {item.status || item.role_name || (item.is_active === false ? "Inactive" : "Active")}
                    </PortalBadge>
                  </div>
                ))}
              </div>
            )}
          </PortalCard>
        )
      ) : (
        <PortalCard className="p-6 text-xs text-slate-600 space-y-2">
          <p className="font-semibold text-slate-900">
            Authorized Branch Workspace ({activeBranch?.name})
          </p>
          <p>
            Route guard verified for <code>{requiredPermission}</code>. Branch-scoped actions for{" "}
            {title} operate exclusively within {activeBranch?.name}.
          </p>
        </PortalCard>
      )}
    </div>
  );
}
