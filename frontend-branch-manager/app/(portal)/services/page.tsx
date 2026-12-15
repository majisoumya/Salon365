"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ConfirmModal } from "@/components/confirm-modal";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  usePortalAuth,
} from "@salon360/portal-shared";
import { Lock, RefreshCw, Save, Search, Sparkles } from "lucide-react";

interface BranchServiceItem {
  id: string;
  service_id: string;
  service_name?: string;
  name?: string;
  category_name?: string;
  duration_min: number;
  base_price: string | number;
  buffer_before_min: number;
  buffer_after_min: number;
  advance_type: "none" | "percent" | "fixed";
  advance_value: string | number;
  is_active: boolean;
}

export default function BranchServicesPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canManage = hasPermission("services.manage", branchId);

  const [services, setServices] = useState<BranchServiceItem[]>([]);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<BranchServiceItem | null>(null);
  const [price, setPrice] = useState("");
  const [duration, setDuration] = useState("");
  const [bufBefore, setBufBefore] = useState("0");
  const [bufAfter, setBufAfter] = useState("0");
  const [isActive, setIsActive] = useState(true);

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [confirmDeactivate, setConfirmDeactivate] = useState(false);

  const loadServices = useCallback(async () => {
    if (!branchId || !canManage) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const res = await apiFetch(`/branches/${branchId}/services`);
      if (res.ok) {
        const data: BranchServiceItem[] = await res.json();
        setServices(data);
        if (data.length > 0 && !selected) {
          selectService(data[0]);
        }
      }
    } catch {
      setMsg({ type: "error", text: "Failed to load branch services." });
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canManage, apiFetch]);

  useEffect(() => {
    loadServices();
  }, [loadServices]);

  const selectService = (item: BranchServiceItem) => {
    setSelected(item);
    setPrice(String(item.base_price ?? ""));
    setDuration(String(item.duration_min ?? ""));
    setBufBefore(String(item.buffer_before_min ?? 0));
    setBufAfter(String(item.buffer_after_min ?? 0));
    setIsActive(Boolean(item.is_active));
    setMsg(null);
  };

  if (!canManage) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Missing <code>services.manage</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const executeSave = async () => {
    if (!branchId || !selected) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/branches/${branchId}/services/${selected.service_id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          base_price: Number(price),
          duration_min: Number(duration),
          buffer_before_min: Number(bufBefore),
          buffer_after_min: Number(bufAfter),
          advance_type: selected.advance_type || "none",
          advance_value: Number(selected.advance_value || 0),
          is_active: isActive,
        }),
      });
      if (res.ok) {
        const updated: BranchServiceItem = await res.json();
        selectService(updated);
        await loadServices();
        setMsg({
          type: "success",
          text: `Updated "${selected.service_name || selected.name}" for ${activeBranch?.name}. Customer booking site synced.`,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to update service." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (selected?.is_active && !isActive) {
      setConfirmDeactivate(true);
    } else {
      executeSave();
    }
  };

  const filtered = services.filter((s) => {
    const label = (s.service_name || s.name || "").toLowerCase();
    return !search.trim() || label.includes(search.toLowerCase());
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Branch Services &amp; Pricing</h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Adjust branch-specific pricing, durations, buffers, and availability on the booking site.
          </p>
        </div>
        <PortalButton variant="outline" onClick={loadServices} disabled={isLoading}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Refresh
        </PortalButton>
      </div>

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

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <PortalCard className="p-4 space-y-3">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
            <PortalInput
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search branch services..."
              className="pl-8"
            />
          </div>
          <div className="space-y-1.5 max-h-[520px] overflow-y-auto">
            {isLoading ? (
              <p className="text-xs text-slate-500 py-6 text-center">Loading...</p>
            ) : filtered.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center">No services found.</p>
            ) : (
              filtered.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => selectService(s)}
                  className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-1 ${
                    selected?.id === s.id
                      ? "bg-rose-50 border-rose-300"
                      : "bg-white hover:bg-slate-50 border-slate-200"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900 truncate">
                      {s.service_name || s.name}
                    </span>
                    <PortalBadge variant={s.is_active ? "success" : "warning"}>
                      {s.is_active ? "Active" : "Paused"}
                    </PortalBadge>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    ₹{s.base_price} · {s.duration_min} mins
                  </p>
                </button>
              ))
            )}
          </div>
        </PortalCard>

        <PortalCard className="lg:col-span-2 p-5">
          {!selected ? (
            <div className="py-12 text-center text-xs text-slate-500">
              Select a service to configure branch pricing and availability.
            </div>
          ) : (
            <form onSubmit={handleSave} className="space-y-4">
              <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
                <Sparkles className="w-4 h-4 text-rose-600" />
                <h2 className="text-sm font-bold text-slate-900">
                  {selected.service_name || selected.name}
                </h2>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Branch Price (₹)</label>
                  <PortalInput
                    type="number"
                    step="0.01"
                    min="0"
                    required
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Duration (mins)</label>
                  <PortalInput
                    type="number"
                    min="5"
                    max="720"
                    required
                    value={duration}
                    onChange={(e) => setDuration(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Buffer Before (mins)</label>
                  <PortalInput
                    type="number"
                    min="0"
                    max="120"
                    value={bufBefore}
                    onChange={(e) => setBufBefore(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Buffer After (mins)</label>
                  <PortalInput
                    type="number"
                    min="0"
                    max="120"
                    value={bufAfter}
                    onChange={(e) => setBufAfter(e.target.value)}
                  />
                </div>
              </div>

              <label className="flex items-center gap-2 text-xs font-semibold text-slate-700 pt-1">
                <input
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                />
                Available for customer booking at {activeBranch?.name}
              </label>

              <PortalButton type="submit" disabled={isSaving}>
                <Save className="w-3.5 h-3.5 mr-1.5" />
                {isSaving ? "Saving..." : "Save Branch Service Config"}
              </PortalButton>
            </form>
          )}
        </PortalCard>
      </div>

      <ConfirmModal
        isOpen={confirmDeactivate}
        title="Deactivate Service at Branch?"
        description={`Disabling "${selected?.service_name || selected?.name}" will immediately remove it from customer booking at ${activeBranch?.name}.`}
        confirmText="Deactivate Service"
        variant="destructive"
        isLoading={isSaving}
        onClose={() => setConfirmDeactivate(false)}
        onConfirm={async () => {
          setConfirmDeactivate(false);
          await executeSave();
        }}
      />
    </div>
  );
}
