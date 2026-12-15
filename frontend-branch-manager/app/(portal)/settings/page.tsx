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
import { CalendarOff, Clock, Lock, MapPin, Save, ShieldCheck, Trash2 } from "lucide-react";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

interface HoursItem {
  weekday: number;
  open_time: string;
  close_time: string;
  is_closed: boolean;
}

interface ClosureItem {
  id: string;
  start_date: string;
  end_date: string;
  reason: string;
}

export default function BranchSettingsPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canManage = hasPermission("settings.manage", branchId);

  const [tab, setTab] = useState<"profile" | "hours" | "closures" | "policies">("profile");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [confirmState, setConfirmState] = useState<{
    title: string;
    description: string;
    variant: "primary" | "destructive";
    onConfirm: () => Promise<void>;
  } | null>(null);

  // Profile
  const [name, setName] = useState("");
  const [city, setCity] = useState("");
  const [address, setAddress] = useState("");
  const [phone, setPhone] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kolkata");

  // Hours
  const [hours, setHours] = useState<HoursItem[]>(
    WEEKDAYS.map((_, idx) => ({ weekday: idx, open_time: "09:00", close_time: "21:00", is_closed: false }))
  );

  // Closures
  const [closures, setClosures] = useState<ClosureItem[]>([]);
  const [closureStart, setClosureStart] = useState("");
  const [closureEnd, setClosureEnd] = useState("");
  const [closureReason, setClosureReason] = useState("");

  // Policies
  const [settingsJson, setSettingsJson] = useState<Record<string, any>>({});

  const loadAll = useCallback(async () => {
    if (!branchId || !canManage) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const [bRes, hRes, cRes, sRes] = await Promise.all([
        apiFetch(`/branches/${branchId}`),
        apiFetch(`/branches/${branchId}/hours`),
        apiFetch(`/branches/${branchId}/closures`),
        apiFetch(`/branches/${branchId}/settings`),
      ]);
      if (bRes.ok) {
        const b = await bRes.json();
        setName(b.name || "");
        setCity(b.city || "");
        setAddress(b.address || "");
        setPhone(b.phone || "");
        setTimezone(b.timezone || "Asia/Kolkata");
      }
      if (hRes.ok) {
        const hData: HoursItem[] = await hRes.json();
        if (Array.isArray(hData) && hData.length > 0) {
          setHours(
            WEEKDAYS.map((_, idx) => {
              const found = hData.find((x) => x.weekday === idx);
              return found
                ? {
                    weekday: idx,
                    open_time: (found.open_time || "09:00").slice(0, 5),
                    close_time: (found.close_time || "21:00").slice(0, 5),
                    is_closed: Boolean(found.is_closed),
                  }
                : { weekday: idx, open_time: "09:00", close_time: "21:00", is_closed: false };
            })
          );
        }
      }
      if (cRes.ok) setClosures(await cRes.json());
      if (sRes.ok) {
        const sData = await sRes.json();
        setSettingsJson(sData?.settings || sData || {});
      }
    } catch {
      setMsg({ type: "error", text: "Failed to load branch settings." });
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canManage, apiFetch]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  if (!canManage) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-slate-900">Access Denied</h1>
        <p className="text-xs text-slate-600">
          Missing <code>settings.manage</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/branches/${branchId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, city, address, phone, timezone }),
      });
      if (res.ok) {
        setMsg({ type: "success", text: "Branch profile updated." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Update failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveHours = async () => {
    if (!branchId) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/branches/${branchId}/hours`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ hours }),
      });
      if (res.ok) {
        setMsg({ type: "success", text: "Weekly operating hours saved and synced." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to save hours." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleAddClosure = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId || !closureStart || !closureEnd || !closureReason.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/branches/${branchId}/closures`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          start_date: closureStart,
          end_date: closureEnd,
          reason: closureReason.trim(),
        }),
      });
      if (res.ok) {
        setClosureStart("");
        setClosureEnd("");
        setClosureReason("");
        await loadAll();
        setMsg({ type: "success", text: "Branch holiday/closure scheduled." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to add closure." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteClosure = (c: ClosureItem) => {
    if (!branchId) return;
    setConfirmState({
      title: "Remove Scheduled Closure?",
      description: `Delete closure "${c.reason}" (${c.start_date} to ${c.end_date})? Customers will be able to book slots during these dates.`,
      variant: "destructive",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await apiFetch(`/branches/${branchId}/closures/${c.id}`, {
            method: "DELETE",
          });
          if (res.ok) {
            await loadAll();
            setMsg({ type: "success", text: "Closure removed." });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  const handleSavePolicies = () => {
    if (!branchId) return;
    setConfirmState({
      title: "Save Branch Operational Policies?",
      description: `Apply updated booking & cancellation rules to ${activeBranch?.name}?`,
      variant: "primary",
      onConfirm: async () => {
        setIsSaving(true);
        try {
          const res = await apiFetch(`/branches/${branchId}/settings`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ settings: settingsJson }),
          });
          if (res.ok) {
            await loadAll();
            setMsg({ type: "success", text: "Operational policies saved." });
          } else {
            const err = await res.json().catch(() => ({}));
            setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to save policies." });
          }
        } finally {
          setIsSaving(false);
        }
      },
    });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">Branch Profile &amp; Operations</h1>
            <PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Configure branch details, operating hours, closures, and local booking policies.
          </p>
        </div>

        <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-xl w-fit flex-wrap">
          {[
            { id: "profile", label: "Profile", icon: MapPin },
            { id: "hours", label: "Hours", icon: Clock },
            { id: "closures", label: "Closures", icon: CalendarOff },
            { id: "policies", label: "Policies", icon: ShieldCheck },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as any)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-all ${
                tab === t.id ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
              }`}
            >
              <t.icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          ))}
        </div>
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

      {isLoading ? (
        <PortalCard className="p-8 text-center text-xs text-slate-500">Loading branch settings...</PortalCard>
      ) : (
        <>
          {tab === "profile" && (
            <PortalCard className="p-5">
              <form onSubmit={handleSaveProfile} className="space-y-4 max-w-2xl">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">Branch Name</label>
                    <PortalInput required value={name} onChange={(e) => setName(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">City</label>
                    <PortalInput required value={city} onChange={(e) => setCity(e.target.value)} />
                  </div>
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">Physical Address</label>
                  <PortalInput value={address} onChange={(e) => setAddress(e.target.value)} />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">Phone</label>
                    <PortalInput value={phone} onChange={(e) => setPhone(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">Timezone</label>
                    <PortalInput value={timezone} onChange={(e) => setTimezone(e.target.value)} />
                  </div>
                </div>
                <PortalButton type="submit" disabled={isSaving}>
                  <Save className="w-3.5 h-3.5 mr-1.5" />
                  {isSaving ? "Saving..." : "Save Profile"}
                </PortalButton>
              </form>
            </PortalCard>
          )}

          {tab === "hours" && (
            <PortalCard className="p-5 space-y-4">
              <div className="space-y-2">
                {hours.map((h, idx) => (
                  <div
                    key={h.weekday}
                    className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-xl border border-slate-200 bg-slate-50/50 text-xs"
                  >
                    <span className="font-bold text-slate-900 w-28">{WEEKDAYS[idx]}</span>
                    <label className="flex items-center gap-2 text-slate-700">
                      <input
                        type="checkbox"
                        checked={h.is_closed}
                        onChange={(e) =>
                          setHours((prev) =>
                            prev.map((row, i) => (i === idx ? { ...row, is_closed: e.target.checked } : row))
                          )
                        }
                      />
                      Closed
                    </label>
                    <div className="flex items-center gap-2">
                      <PortalInput
                        type="time"
                        disabled={h.is_closed}
                        value={h.open_time}
                        onChange={(e) =>
                          setHours((prev) =>
                            prev.map((row, i) => (i === idx ? { ...row, open_time: e.target.value } : row))
                          )
                        }
                        className="w-32"
                      />
                      <span className="text-slate-400">to</span>
                      <PortalInput
                        type="time"
                        disabled={h.is_closed}
                        value={h.close_time}
                        onChange={(e) =>
                          setHours((prev) =>
                            prev.map((row, i) => (i === idx ? { ...row, close_time: e.target.value } : row))
                          )
                        }
                        className="w-32"
                      />
                    </div>
                  </div>
                ))}
              </div>
              <PortalButton onClick={handleSaveHours} disabled={isSaving}>
                <Save className="w-3.5 h-3.5 mr-1.5" />
                {isSaving ? "Saving..." : "Save Weekly Hours"}
              </PortalButton>
            </PortalCard>
          )}

          {tab === "closures" && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <PortalCard className="p-5 space-y-3 h-fit">
                <h2 className="text-sm font-bold text-slate-900">Schedule Closure</h2>
                <form onSubmit={handleAddClosure} className="space-y-3">
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">Start Date</label>
                    <PortalInput
                      type="date"
                      required
                      value={closureStart}
                      onChange={(e) => setClosureStart(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">End Date</label>
                    <PortalInput
                      type="date"
                      required
                      value={closureEnd}
                      onChange={(e) => setClosureEnd(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">Reason</label>
                    <PortalInput
                      required
                      value={closureReason}
                      onChange={(e) => setClosureReason(e.target.value)}
                      placeholder="e.g. Festive Holiday"
                    />
                  </div>
                  <PortalButton type="submit" disabled={isSaving} className="w-full justify-center">
                    Add Closure
                  </PortalButton>
                </form>
              </PortalCard>

              <PortalCard className="lg:col-span-2 p-5 space-y-3">
                <h2 className="text-sm font-bold text-slate-900">Scheduled Closures</h2>
                {closures.length === 0 ? (
                  <p className="text-xs text-slate-500 py-6 text-center">No closures scheduled.</p>
                ) : (
                  <div className="space-y-2">
                    {closures.map((c) => (
                      <div
                        key={c.id}
                        className="flex items-center justify-between p-3 rounded-xl border border-slate-200 bg-slate-50/50 text-xs"
                      >
                        <div>
                          <p className="font-bold text-slate-900">{c.reason}</p>
                          <p className="text-[11px] text-slate-500">
                            {c.start_date} → {c.end_date}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleDeleteClosure(c)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </PortalCard>
            </div>
          )}

          {tab === "policies" && (
            <PortalCard className="p-5 space-y-4 max-w-2xl">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">
                    Booking Lead Time (mins)
                  </label>
                  <PortalInput
                    type="number"
                    value={settingsJson.min_booking_lead_minutes ?? 30}
                    onChange={(e) =>
                      setSettingsJson((p) => ({ ...p, min_booking_lead_minutes: Number(e.target.value) }))
                    }
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-slate-700">
                    Cancellation Window (hours)
                  </label>
                  <PortalInput
                    type="number"
                    value={settingsJson.free_cancellation_hours ?? 12}
                    onChange={(e) =>
                      setSettingsJson((p) => ({ ...p, free_cancellation_hours: Number(e.target.value) }))
                    }
                  />
                </div>
              </div>
              <PortalButton onClick={handleSavePolicies} disabled={isSaving}>
                <Save className="w-3.5 h-3.5 mr-1.5" />
                Save Branch Policies
              </PortalButton>
            </PortalCard>
          )}
        </>
      )}

      <ConfirmModal
        isOpen={Boolean(confirmState)}
        title={confirmState?.title || ""}
        description={confirmState?.description || ""}
        variant={confirmState?.variant || "primary"}
        isLoading={isSaving}
        onClose={() => setConfirmState(null)}
        onConfirm={async () => {
          if (!confirmState) return;
          const fn = confirmState.onConfirm;
          setConfirmState(null);
          await fn();
        }}
      />
    </div>
  );
}
