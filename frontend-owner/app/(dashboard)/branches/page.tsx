"use client";

import React, { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch, Branch, BranchHoursItem, BranchClosureItem } from "@/lib/branch-context";
import { ConfirmDialog } from "@/components/ui/dialog";
import {
  Building2,
  Clock,
  CalendarOff,
  Sliders,
  Copy,
  Plus,
  Save,
  Trash2,
  CheckCircle2,
  AlertCircle,
  MapPin,
  Phone,
  Globe,
  RotateCcw,
  MessageSquare,
  Send,
  ShieldCheck,
  Bot,
} from "lucide-react";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

export default function BranchesPage() {
  const { token, isOwner, hasPermission } = useAuth();
  const { branches, refreshBranches } = useBranch();
  const [selectedBranchId, setSelectedBranchId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"profile" | "hours" | "closures" | "settings" | "clone">("profile");

  // Selected Branch Data
  const selectedBranch = branches.find((b) => b.id === selectedBranchId) || branches[0] || null;

  // Form states
  const [profileForm, setProfileForm] = useState({
    name: "",
    address: "",
    city: "",
    phone: "",
    whatsapp_phone_number_id: "",
    timezone: "Asia/Kolkata",
    is_active: true,
  });

  const [hoursForm, setHoursForm] = useState<BranchHoursItem[]>([]);
  const [closures, setClosures] = useState<BranchClosureItem[]>([]);
  const [newClosure, setNewClosure] = useState({
    start_date: "",
    end_date: "",
    reason: "",
  });

  const [settingsForm, setSettingsForm] = useState({
    "booking.slot_interval_min": 15,
    "booking.min_notice_minutes": 60,
    "booking.max_advance_days": 30,
    "payment.advance_default_type": "percent",
    "payment.advance_default_value": 20,
    "cancellation.refund_window_hours": 4,
    "whatsapp.business_hours_message": "",
  });

  const [cancellationPolicy, setCancellationPolicy] = useState<{
    windows: { hours_before_min: number; outcome: "wallet_credit" | "refund_to_source" | "forfeit" | "partial"; credit_percent: number }[];
    refund_to_source_allowed: boolean;
    no_show_outcome: "forfeit" | "wallet_credit";
    credit_validity_days: number;
    wallet_auto_apply: boolean;
    wallet_max_apply_percent: number;
    max_extension_days: number;
  }>({
    windows: [
      { hours_before_min: 24, outcome: "wallet_credit", credit_percent: 100 },
      { hours_before_min: 4, outcome: "wallet_credit", credit_percent: 50 },
      { hours_before_min: 0, outcome: "forfeit", credit_percent: 0 },
    ],
    refund_to_source_allowed: true,
    no_show_outcome: "forfeit",
    credit_validity_days: 90,
    wallet_auto_apply: true,
    wallet_max_apply_percent: 100,
    max_extension_days: 90,
  });

  const [cloneSourceId, setCloneSourceId] = useState<string>("");
  const [cloneReloadTick, setCloneReloadTick] = useState(0);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [newBranchData, setNewBranchData] = useState({
    name: "",
    code: "",
    address: "",
    city: "",
    phone: "",
    whatsapp_phone_number_id: "",
    timezone: "Asia/Kolkata",
    clone_from_branch_id: "",
  });

  const [statusMessage, setStatusMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Step 18: WhatsApp Integration & Sandbox Diagnostics State
  const [waStatus, setWaStatus] = useState<{
    provider: string;
    sandbox_mode: boolean;
    api_version: string;
    credentials_configured: boolean;
    app_secret_configured: boolean;
    verify_token_configured: boolean;
    phone_number_id_configured: boolean;
    webhook_url_path: string;
    branches_configured_count: number;
    total_conversations: number;
    total_messages: number;
    templates_registered_count: number;
    setup_notes: string[];
  } | null>(null);
  const [waConversations, setWaConversations] = useState<
    {
      id: string;
      wa_phone: string;
      customer_name?: string | null;
      kind: string;
      is_within_24h_window: boolean;
      last_message_preview?: string | null;
      unread_count: number;
    }[]
  >([]);
  const [waTestPhone, setWaTestPhone] = useState("+919876543210");
  const [waTestBody, setWaTestBody] = useState("Hi, what are your haircut prices and available slots tomorrow?");
  const [aiTurnResult, setAiTurnResult] = useState<{
    status: string;
    reply_text: string;
    escalated: boolean;
    tools_used: string[];
    guardrail_passed: boolean;
    prompt_version: string;
    llm_model: string;
  } | null>(null);

  // Sync state when selected branch changes
  useEffect(() => {
    if (selectedBranch) {
      setSelectedBranchId(selectedBranch.id);
      setProfileForm({
        name: selectedBranch.name,
        address: selectedBranch.address,
        city: selectedBranch.city,
        phone: selectedBranch.phone,
        whatsapp_phone_number_id: selectedBranch.whatsapp_phone_number_id || "",
        timezone: selectedBranch.timezone,
        is_active: selectedBranch.is_active,
      });

      // Initialize 7 weekdays
      const mappedHours: BranchHoursItem[] = Array.from({ length: 7 }, (_, i) => {
        const found = selectedBranch.hours?.find((h) => h.weekday === i);
        return (
          found || {
            weekday: i,
            open_time: i === 6 ? "10:00" : "09:00",
            close_time: i === 6 ? "19:00" : "20:00",
            is_closed: false,
          }
        );
      });
      setHoursForm(mappedHours);
      setClosures(selectedBranch.closures || []);

      // Fetch branch effective settings & cancellation policy
      if (token) {
        fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/settings`, {
          headers: { Authorization: `Bearer ${token}` },
        })
          .then((res) => (res.ok ? res.json() : {}))
          .then((data) => {
            setSettingsForm((prev) => ({
              ...prev,
              ...data,
            }));
          })
          .catch(() => {});

        fetch(`${API_BASE_URL}/cancellations/policy?branch_id=${selectedBranch.id}`, {
          headers: { Authorization: `Bearer ${token}` },
        })
          .then((res) => (res.ok ? res.json() : null))
          .then((pol) => {
            if (pol && Array.isArray(pol.windows)) {
              setCancellationPolicy(pol);
            }
          })
          .catch(() => {});

        fetch(`${API_BASE_URL}/whatsapp/status`, {
          headers: { Authorization: `Bearer ${token}` },
        })
          .then((res) => (res.ok ? res.json() : null))
          .then((st) => {
            if (st) setWaStatus(st);
          })
          .catch(() => {});

        fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/conversations?limit=10`, {
          headers: { Authorization: `Bearer ${token}` },
        })
          .then((res) => (res.ok ? res.json() : []))
          .then((convs) => {
            if (Array.isArray(convs)) setWaConversations(convs);
          })
          .catch(() => {});
      }
    }
  }, [selectedBranchId, branches, cloneReloadTick, token]);

  const handleUpdateProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBranch || !token) return;

    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}`, {
        method: "PATCH",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(profileForm),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to update branch profile.");
      }

      await refreshBranches();
      setStatusMessage({ type: "success", text: "Branch profile updated successfully!" });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleUpdateHours = async () => {
    if (!selectedBranch || !token) return;

    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/hours`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ hours: hoursForm }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to update operating hours.");
      }

      await refreshBranches();
      setStatusMessage({ type: "success", text: "7-day operating hours saved successfully!" });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAddClosure = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBranch || !token) return;

    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/closures`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(newClosure),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to schedule closure.");
      }

      const created = await res.json();
      setClosures((prev) => [...prev, created]);
      setNewClosure({ start_date: "", end_date: "", reason: "" });
      setStatusMessage({ type: "success", text: "Holiday / Closure added successfully!" });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteClosure = async (closureId: string) => {
    if (!selectedBranch || !token) return;

    try {
      const res = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/closures/${closureId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });

      if (!res.ok) {
        throw new Error("Failed to delete closure.");
      }

      setClosures((prev) => prev.filter((c) => c.id !== closureId));
      setStatusMessage({ type: "success", text: "Holiday removed." });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    }
  };

  const handleSaveSettings = async () => {
    if (!selectedBranch || !token) return;

    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/settings`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ settings: settingsForm }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to save operational settings.");
      }

      setStatusMessage({ type: "success", text: "Operational business policies updated and persisted!" });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSaveCancellationPolicy = async () => {
    if (!selectedBranch || !token) return;
    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(
        `${API_BASE_URL}/cancellations/policy?branch_id=${selectedBranch.id}`,
        {
          method: "PUT",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(cancellationPolicy),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.message || "Failed to update cancellation & wallet policy.");
      }
      setCancellationPolicy(await res.json());
      setStatusMessage({
        type: "success",
        text: "Cancellation windows, carry-forward credit validity, and wallet rules saved!",
      });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSimulateWhatsAppInbound = async () => {
    if (!selectedBranch || !token) return;
    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/whatsapp/sandbox/simulate-webhook`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          branch_id: selectedBranch.id,
          from_phone: waTestPhone,
          msg_type: "text",
          body: waTestBody,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to simulate inbound webhook.");
      }
      const data = await res.json();
      setStatusMessage({
        type: "success",
        text: `Sandbox webhook processed: ${data.messages_processed} inbound, ${data.duplicates_ignored} duplicate(s), ${data.opt_outs_processed} opt-out(s).`,
      });
      const [stRes, convRes] = await Promise.all([
        fetch(`${API_BASE_URL}/whatsapp/status`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/conversations?limit=10`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ]);
      if (stRes.ok) setWaStatus(await stRes.json());
      if (convRes.ok) setWaConversations(await convRes.json());
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSendWhatsAppTestTemplate = async () => {
    if (!selectedBranch || !token) return;
    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/whatsapp/send`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          branch_id: selectedBranch.id,
          to_phone: waTestPhone,
          msg_type: "template",
          template_key: "booking_confirmation",
          template_vars: {
            customer_name: "Sandbox Client",
            service_name: "Signature Haircut",
            appointment_time: "Tomorrow 11:00 AM",
            branch_name: selectedBranch.name,
          },
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to dispatch WhatsApp template.");
      }
      const msg = await res.json();
      setStatusMessage({
        type: "success",
        text: `Outbound template status: ${msg.status} (${msg.wa_message_id || msg.id}).`,
      });
      const stRes = await fetch(`${API_BASE_URL}/whatsapp/status`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (stRes.ok) setWaStatus(await stRes.json());
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleTestAiReceptionist = async () => {
    if (!selectedBranch || !token) return;
    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/receptionist/turn`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          branch_id: selectedBranch.id,
          from_phone: waTestPhone,
          message_text: waTestBody,
          msg_type: "text",
          send_whatsapp_reply: true,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "AI receptionist turn failed.");
      }
      const data = await res.json();
      setAiTurnResult(data);
      setStatusMessage({
        type: data.escalated ? "error" : "success",
        text: data.escalated
          ? `AI receptionist escalated to human staff (${data.escalation_reason || "escalated"}).`
          : `AI receptionist replied via ${data.llm_model} (${data.tools_used?.length || 0} tool call(s)).`,
      });
      const convRes = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/conversations?limit=10`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (convRes.ok) setWaConversations(await convRes.json());
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCloneSettings = async () => {
    if (!selectedBranch || !cloneSourceId || !token) return;

    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const res = await fetch(`${API_BASE_URL}/branches/${selectedBranch.id}/clone-settings`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ source_branch_id: cloneSourceId }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to clone settings.");
      }

      await refreshBranches();
      setCloneReloadTick((t) => t + 1);
      setStatusMessage({ type: "success", text: "Hours and operational policies cloned successfully!" });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCreateBranch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;

    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const payload = {
        ...newBranchData,
        clone_from_branch_id: newBranchData.clone_from_branch_id || null,
      };
      const res = await fetch(`${API_BASE_URL}/branches`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to create branch.");
      }

      const created = await res.json();
      await refreshBranches();
      setSelectedBranchId(created.id);
      setCloneReloadTick((t) => t + 1);
      setShowCreateModal(false);
      const cloned = Boolean(newBranchData.clone_from_branch_id);
      setNewBranchData({
        name: "",
        code: "",
        address: "",
        city: "",
        phone: "",
        whatsapp_phone_number_id: "",
        timezone: "Asia/Kolkata",
        clone_from_branch_id: "",
      });
      setStatusMessage({
        type: "success",
        text: cloned
          ? `Branch '${created.name}' created with cloned hours and operational policies!`
          : `Branch '${created.name}' created with default 7-day hours!`,
      });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteBranch = async () => {
    if (!selectedBranch || !token) return;
    setIsSubmitting(true);
    setStatusMessage(null);
    try {
      const deletedName = selectedBranch.name;
      const deletedId = selectedBranch.id;
      const res = await fetch(`${API_BASE_URL}/branches/${deletedId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to delete branch.");
      }
      setShowDeleteModal(false);
      await refreshBranches();
      const remaining = branches.filter((b) => b.id !== deletedId);
      if (remaining.length > 0) {
        setSelectedBranchId(remaining[0].id);
      }
      setStatusMessage({ type: "success", text: `Branch '${deletedName}' deleted successfully.` });
    } catch (err: any) {
      setStatusMessage({ type: "error", text: err.message });
      setShowDeleteModal(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h2 className="text-xl font-bold tracking-tight flex items-center gap-2">
            <Building2 className="w-5 h-5 text-primary" />
            Branch & Operations Management
          </h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            Manage multi-branch locations, 7-day operating hours, holiday closures, and booking policies.
          </p>
        </div>

        {(isOwner || hasPermission("branches.manage")) && (
          <button
            onClick={() => setShowCreateModal(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-sm w-fit"
          >
            <Plus className="w-4 h-4" />
            <span>Add New Branch</span>
          </button>
        )}
      </div>

      {statusMessage && (
        <div
          className={`p-3.5 rounded-xl text-xs font-medium flex items-center gap-2 ${
            statusMessage.type === "success"
              ? "bg-emerald-50 text-emerald-800 border border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800"
              : "bg-rose-50 text-rose-800 border border-rose-200 dark:bg-rose-950 dark:text-rose-300 dark:border-rose-800"
          }`}
        >
          {statusMessage.type === "success" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertCircle className="w-4 h-4 shrink-0" />
          )}
          <span>{statusMessage.text}</span>
        </div>
      )}

      {/* Branch Selection Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {branches.map((b) => {
          const isSelected = selectedBranch?.id === b.id;
          return (
            <div
              key={b.id}
              onClick={() => setSelectedBranchId(b.id)}
              className={`p-4 rounded-2xl border text-xs cursor-pointer transition-all space-y-2.5 ${
                isSelected
                  ? "bg-primary/5 border-primary shadow-sm"
                  : "bg-card hover:bg-muted/50 border-border"
              }`}
            >
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="font-bold text-sm text-foreground">{b.name}</h3>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-muted text-muted-foreground uppercase">
                    Code: {b.code}
                  </span>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                    b.is_active
                      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                      : "bg-muted text-muted-foreground"
                  }`}
                >
                  {b.is_active ? "Active" : "Inactive"}
                </span>
              </div>

              <div className="space-y-1 text-muted-foreground text-[11px]">
                <p className="flex items-center gap-1.5">
                  <MapPin className="w-3 h-3 text-primary shrink-0" />
                  <span className="truncate">{b.address}, {b.city}</span>
                </p>
                <p className="flex items-center gap-1.5">
                  <Phone className="w-3 h-3 text-primary shrink-0" />
                  <span>{b.phone}</span>
                </p>
                <p className="flex items-center gap-1.5">
                  <Globe className="w-3 h-3 text-primary shrink-0" />
                  <span>{b.timezone}</span>
                </p>
              </div>
            </div>
          );
        })}
      </div>

      {/* Selected Branch Detailed Operations Panel */}
      {selectedBranch && (
        <div className="bg-card rounded-2xl border border-border shadow-sm p-6 space-y-6">
          {/* Branch Selector Option Bar */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-border">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Selected Branch Settings
              </p>
              <h3 className="text-sm font-bold text-foreground">
                {selectedBranch.name} <span className="text-xs font-normal text-muted-foreground">({selectedBranch.code})</span>
              </h3>
            </div>
            <div className="flex items-center gap-2">
              <label htmlFor="branch-edit-select" className="text-xs font-medium text-muted-foreground whitespace-nowrap">
                Choose Branch:
              </label>
              <select
                id="branch-edit-select"
                value={selectedBranch.id}
                onChange={(e) => {
                  setSelectedBranchId(e.target.value);
                  setStatusMessage(null);
                }}
                className="px-3 py-2 text-xs font-semibold rounded-xl border border-border bg-background text-foreground min-w-[210px]"
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} — {b.city} ({b.code})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Tabs */}
          <div className="flex flex-wrap items-center gap-2 border-b border-border pb-3">
            {[
              { id: "profile", label: "Location & Profile", icon: Building2 },
              { id: "hours", label: "Opening Hours", icon: Clock },
              { id: "closures", label: "Holidays & Closures", icon: CalendarOff },
              { id: "settings", label: "Operational Policies", icon: Sliders },
              { id: "clone", label: "Clone Settings", icon: Copy },
            ].map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as any)}
                  className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold transition-all ${
                    isActive
                      ? "bg-primary text-primary-foreground shadow-sm"
                      : "text-muted-foreground hover:bg-muted"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          {/* Tab 1: Profile & Location */}
          {activeTab === "profile" && (
            <>
            <form onSubmit={handleUpdateProfile} className="space-y-4 max-w-2xl">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Branch Name</label>
                  <input
                    type="text"
                    value={profileForm.name}
                    onChange={(e) => setProfileForm({ ...profileForm, name: e.target.value })}
                    required
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">City</label>
                  <input
                    type="text"
                    value={profileForm.city}
                    onChange={(e) => setProfileForm({ ...profileForm, city: e.target.value })}
                    required
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="sm:col-span-2 space-y-1">
                  <label className="text-xs font-medium text-foreground">Physical Address</label>
                  <input
                    type="text"
                    value={profileForm.address}
                    onChange={(e) => setProfileForm({ ...profileForm, address: e.target.value })}
                    required
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Phone Number</label>
                  <input
                    type="text"
                    value={profileForm.phone}
                    onChange={(e) => setProfileForm({ ...profileForm, phone: e.target.value })}
                    required
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">WhatsApp Phone ID</label>
                  <input
                    type="text"
                    value={profileForm.whatsapp_phone_number_id}
                    onChange={(e) => setProfileForm({ ...profileForm, whatsapp_phone_number_id: e.target.value })}
                    placeholder="e.g. Meta Cloud Phone ID"
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Timezone (IANA)</label>
                  <input
                    type="text"
                    value={profileForm.timezone}
                    onChange={(e) => setProfileForm({ ...profileForm, timezone: e.target.value })}
                    required
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="flex items-center gap-2 pt-5">
                  <input
                    type="checkbox"
                    id="is_active"
                    checked={profileForm.is_active}
                    onChange={(e) => setProfileForm({ ...profileForm, is_active: e.target.checked })}
                    className="w-4 h-4 rounded text-primary focus:ring-primary"
                  />
                  <label htmlFor="is_active" className="text-xs font-medium text-foreground">
                    Branch Operational & Active
                  </label>
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                className="px-5 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-1.5 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                <span>Save Profile Changes</span>
              </button>
            </form>

            {(isOwner || hasPermission("branches.delete")) && (
              <div className="mt-8 pt-6 border-t border-border max-w-2xl">
                <div className="p-4 rounded-2xl border border-rose-200 bg-rose-50/60 dark:border-rose-900 dark:bg-rose-950/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div className="space-y-1">
                    <h4 className="text-xs font-bold text-rose-700 dark:text-rose-300">
                      Danger Zone — Delete Branch
                    </h4>
                    <p className="text-[11px] text-rose-600/90 dark:text-rose-300/80">
                      {branches.length <= 1
                        ? "At least one branch must remain active in your organization."
                        : `Archive and remove '${selectedBranch.name}'. Only Owner or roles with branches.delete can perform this action.`}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowDeleteModal(true)}
                    disabled={branches.length <= 1 || isSubmitting}
                    className="px-4 py-2 rounded-xl text-xs font-semibold bg-rose-600 text-white hover:bg-rose-700 transition-all flex items-center gap-1.5 disabled:opacity-50 shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete Branch</span>
                  </button>
                </div>
              </div>
            )}
          </>
          )}

          {/* Tab 2: Weekly Operating Hours */}
          {activeTab === "hours" && (
            <div className="space-y-4 max-w-2xl">
              <p className="text-xs text-muted-foreground">
                Set opening and closing times for each weekday. Appointments will only be scheduled within these windows.
              </p>

              <div className="divide-y divide-border border border-border rounded-2xl overflow-hidden">
                {hoursForm.map((h, idx) => (
                  <div key={h.weekday} className="p-3.5 flex items-center justify-between gap-4 bg-card hover:bg-muted/30 text-xs">
                    <span className="font-semibold w-28 text-foreground">{WEEKDAYS[h.weekday]}</span>

                    <div className="flex items-center gap-3">
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={h.is_closed}
                          onChange={(e) => {
                            const updated = [...hoursForm];
                            updated[idx].is_closed = e.target.checked;
                            setHoursForm(updated);
                          }}
                          className="rounded border-border text-primary focus:ring-primary w-3.5 h-3.5"
                        />
                        <span className="text-muted-foreground">Closed</span>
                      </label>

                      {!h.is_closed ? (
                        <div className="flex items-center gap-2">
                          <input
                            type="time"
                            value={h.open_time.slice(0, 5)}
                            onChange={(e) => {
                              const updated = [...hoursForm];
                              updated[idx].open_time = e.target.value;
                              setHoursForm(updated);
                            }}
                            className="px-2 py-1 rounded-lg border border-border bg-background text-xs"
                          />
                          <span className="text-muted-foreground">to</span>
                          <input
                            type="time"
                            value={h.close_time.slice(0, 5)}
                            onChange={(e) => {
                              const updated = [...hoursForm];
                              updated[idx].close_time = e.target.value;
                              setHoursForm(updated);
                            }}
                            className="px-2 py-1 rounded-lg border border-border bg-background text-xs"
                          />
                        </div>
                      ) : (
                        <span className="text-rose-600 dark:text-rose-400 font-semibold px-2 py-0.5 rounded bg-rose-50 dark:bg-rose-950/40">
                          Closed All Day
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <button
                onClick={handleUpdateHours}
                disabled={isSubmitting}
                className="px-5 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-1.5 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                <span>Save Weekly Hours</span>
              </button>
            </div>
          )}

          {/* Tab 3: Holidays & Closures */}
          {activeTab === "closures" && (
            <div className="space-y-6 max-w-2xl">
              {/* Form to add closure */}
              <form onSubmit={handleAddClosure} className="p-4 rounded-2xl bg-muted/50 border border-border space-y-3">
                <h4 className="text-xs font-bold text-foreground">Schedule Holiday or Maintenance Closure</h4>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <label className="text-[11px] font-medium text-muted-foreground">Start Date</label>
                    <input
                      type="date"
                      value={newClosure.start_date}
                      onChange={(e) => setNewClosure({ ...newClosure, start_date: e.target.value })}
                      required
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-border bg-background"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[11px] font-medium text-muted-foreground">End Date</label>
                    <input
                      type="date"
                      value={newClosure.end_date}
                      onChange={(e) => setNewClosure({ ...newClosure, end_date: e.target.value })}
                      required
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-border bg-background"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[11px] font-medium text-muted-foreground">Reason</label>
                    <input
                      type="text"
                      placeholder="e.g. Diwali Holiday"
                      value={newClosure.reason}
                      onChange={(e) => setNewClosure({ ...newClosure, reason: e.target.value })}
                      required
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-border bg-background"
                    />
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="px-4 py-1.5 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-1"
                >
                  <Plus className="w-3 h-3" />
                  <span>Add Closure</span>
                </button>
              </form>

              {/* List of closures */}
              <div className="space-y-2">
                <h4 className="text-xs font-bold text-foreground">Upcoming Scheduled Closures ({closures.length})</h4>
                {closures.length === 0 ? (
                  <p className="text-xs text-muted-foreground italic">No holidays or closures scheduled.</p>
                ) : (
                  <div className="divide-y divide-border border border-border rounded-xl overflow-hidden text-xs">
                    {closures.map((c) => (
                      <div key={c.id} className="p-3 flex items-center justify-between gap-3 bg-card">
                        <div>
                          <p className="font-semibold text-foreground">{c.reason}</p>
                          <p className="text-muted-foreground text-[11px]">
                            {c.start_date} to {c.end_date}
                          </p>
                        </div>
                        <button
                          onClick={() => handleDeleteClosure(c.id)}
                          className="p-1.5 text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40 rounded-lg transition-all"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Tab 4: Operational Policies & Settings */}
          {activeTab === "settings" && (
            <div className="space-y-4 max-w-2xl">
              <p className="text-xs text-muted-foreground">
                Branch-specific operational policies override organization defaults.
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Appointment Slot Interval (min)</label>
                  <select
                    value={settingsForm["booking.slot_interval_min"]}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, "booking.slot_interval_min": Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                  >
                    <option value={15}>15 Minutes</option>
                    <option value={30}>30 Minutes</option>
                    <option value={60}>60 Minutes</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Minimum Notice for Booking (min)</label>
                  <input
                    type="number"
                    value={settingsForm["booking.min_notice_minutes"]}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, "booking.min_notice_minutes": Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Maximum Advance Booking (days)</label>
                  <input
                    type="number"
                    value={settingsForm["booking.max_advance_days"]}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, "booking.max_advance_days": Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Default Advance Deposit (%)</label>
                  <input
                    type="number"
                    value={settingsForm["payment.advance_default_value"]}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, "payment.advance_default_value": Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Cancellation Window for Refund (hours)</label>
                  <input
                    type="number"
                    value={settingsForm["cancellation.refund_window_hours"]}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, "cancellation.refund_window_hours": Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                  />
                </div>

                <div className="sm:col-span-2 space-y-1">
                  <label className="text-xs font-medium text-foreground">WhatsApp Closed Hours Auto-Greeting</label>
                  <textarea
                    rows={2}
                    value={settingsForm["whatsapp.business_hours_message"]}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, "whatsapp.business_hours_message": e.target.value })
                    }
                    placeholder="Hello! Our branch is currently closed..."
                    className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                  />
                </div>
              </div>

              <button
                onClick={handleSaveSettings}
                disabled={isSubmitting}
                className="px-5 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-1.5 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                <span>Save Operational Policies</span>
              </button>

              {/* Step 17: Cancellation Windows & Wallet Policy Builder */}
              <div className="pt-6 mt-6 border-t border-border space-y-4">
                <div>
                  <h4 className="text-sm font-bold text-foreground">
                    Cancellation Windows & Customer Wallet Policy
                  </h4>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    Snapshotted onto every new booking so future policy edits never alter existing appointments.
                  </p>
                </div>

                {/* Windows Table */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-foreground">Time Notice Windows</label>
                    <button
                      type="button"
                      onClick={() =>
                        setCancellationPolicy({
                          ...cancellationPolicy,
                          windows: [
                            ...cancellationPolicy.windows,
                            { hours_before_min: 12, outcome: "wallet_credit", credit_percent: 75 },
                          ],
                        })
                      }
                      className="text-xs font-semibold text-primary hover:underline flex items-center gap-1"
                    >
                      <Plus className="w-3 h-3" /> Add Window
                    </button>
                  </div>

                  <div className="space-y-2">
                    {cancellationPolicy.windows.map((w, idx) => (
                      <div
                        key={idx}
                        className="grid grid-cols-12 gap-2 items-center p-2.5 rounded-xl bg-muted/40 border border-border text-xs"
                      >
                        <div className="col-span-3">
                          <span className="text-[10px] text-muted-foreground block">Min Hours Notice</span>
                          <input
                            type="number"
                            min={0}
                            value={w.hours_before_min}
                            onChange={(e) => {
                              const next = [...cancellationPolicy.windows];
                              next[idx] = { ...next[idx], hours_before_min: Number(e.target.value) };
                              setCancellationPolicy({ ...cancellationPolicy, windows: next });
                            }}
                            className="w-full px-2 py-1 rounded border border-border bg-background"
                          />
                        </div>
                        <div className="col-span-5">
                          <span className="text-[10px] text-muted-foreground block">Outcome</span>
                          <select
                            value={w.outcome}
                            onChange={(e: any) => {
                              const next = [...cancellationPolicy.windows];
                              next[idx] = { ...next[idx], outcome: e.target.value };
                              setCancellationPolicy({ ...cancellationPolicy, windows: next });
                            }}
                            className="w-full px-2 py-1 rounded border border-border bg-background"
                          >
                            <option value="wallet_credit">Wallet Credit Carry-Forward</option>
                            <option value="refund_to_source">Refund to Source</option>
                            <option value="partial">Partial Credit + Forfeit</option>
                            <option value="forfeit">Forfeit Advance</option>
                          </select>
                        </div>
                        <div className="col-span-3">
                          <span className="text-[10px] text-muted-foreground block">Credit / Refund %</span>
                          <input
                            type="number"
                            min={0}
                            max={100}
                            value={w.credit_percent}
                            onChange={(e) => {
                              const next = [...cancellationPolicy.windows];
                              next[idx] = { ...next[idx], credit_percent: Number(e.target.value) };
                              setCancellationPolicy({ ...cancellationPolicy, windows: next });
                            }}
                            className="w-full px-2 py-1 rounded border border-border bg-background"
                          />
                        </div>
                        <div className="col-span-1 text-right pt-3">
                          {cancellationPolicy.windows.length > 1 && (
                            <button
                              type="button"
                              onClick={() => {
                                const next = cancellationPolicy.windows.filter((_, i) => i !== idx);
                                setCancellationPolicy({ ...cancellationPolicy, windows: next });
                              }}
                              className="text-rose-500 hover:text-rose-700"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="space-y-1">
                    <label className="font-medium text-foreground">Carry-Forward Credit Validity (Days)</label>
                    <input
                      type="number"
                      min={0}
                      max={730}
                      value={cancellationPolicy.credit_validity_days}
                      onChange={(e) =>
                        setCancellationPolicy({
                          ...cancellationPolicy,
                          credit_validity_days: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="font-medium text-foreground">No-Show Policy Outcome</label>
                    <select
                      value={cancellationPolicy.no_show_outcome}
                      onChange={(e: any) =>
                        setCancellationPolicy({ ...cancellationPolicy, no_show_outcome: e.target.value })
                      }
                      className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                    >
                      <option value="forfeit">Forfeit Advance Deposit</option>
                      <option value="wallet_credit">Carry Forward to Wallet</option>
                    </select>
                  </div>
                  <div className="space-y-1">
                    <label className="font-medium text-foreground">Max Wallet Redemption (% of Total)</label>
                    <input
                      type="number"
                      min={1}
                      max={100}
                      value={cancellationPolicy.wallet_max_apply_percent}
                      onChange={(e) =>
                        setCancellationPolicy({
                          ...cancellationPolicy,
                          wallet_max_apply_percent: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="font-medium text-foreground">Max Staff Extension Limit (Days)</label>
                    <input
                      type="number"
                      min={1}
                      max={365}
                      value={cancellationPolicy.max_extension_days}
                      onChange={(e) =>
                        setCancellationPolicy({
                          ...cancellationPolicy,
                          max_extension_days: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap gap-4 text-xs">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={cancellationPolicy.wallet_auto_apply}
                      onChange={(e) =>
                        setCancellationPolicy({ ...cancellationPolicy, wallet_auto_apply: e.target.checked })
                      }
                    />
                    Auto-suggest eligible wallet credit during booking checkout
                  </label>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={cancellationPolicy.refund_to_source_allowed}
                      onChange={(e) =>
                        setCancellationPolicy({
                          ...cancellationPolicy,
                          refund_to_source_allowed: e.target.checked,
                        })
                      }
                    />
                    Allow refund to source payment method when eligible
                  </label>
                </div>

                <button
                  type="button"
                  onClick={handleSaveCancellationPolicy}
                  disabled={isSubmitting}
                  className="px-5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 text-white hover:bg-emerald-700 transition-all flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>Save Cancellation & Wallet Policy</span>
                </button>
              </div>

              {/* Step 18: WhatsApp Cloud API Boundary & Sandbox Diagnostics */}
              <div className="pt-6 mt-6 border-t border-border space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-bold text-foreground flex items-center gap-1.5">
                      <MessageSquare className="w-4 h-4 text-emerald-600" />
                      WhatsApp Business Provider & Webhook Diagnostics
                    </h4>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      Meta Cloud API webhook verification, 24-hour session window, retry boundary, and sandbox simulation.
                    </p>
                  </div>
                  {waStatus && (
                    <span
                      className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
                        waStatus.sandbox_mode
                          ? "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/40 dark:text-amber-200 dark:border-amber-800"
                          : "bg-emerald-50 text-emerald-800 border-emerald-200"
                      }`}
                    >
                      {waStatus.sandbox_mode ? "Sandbox Mode (FakeWhatsApp)" : `Live Meta Cloud (${waStatus.api_version})`}
                    </span>
                  )}
                </div>

                {waStatus && (
                  <div className="space-y-3">
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                      <div className="p-2.5 rounded-xl bg-muted/40 border border-border">
                        <span className="text-[10px] text-muted-foreground block">Webhook Endpoint</span>
                        <span className="font-mono font-semibold text-foreground">{waStatus.webhook_url_path}</span>
                      </div>
                      <div className="p-2.5 rounded-xl bg-muted/40 border border-border">
                        <span className="text-[10px] text-muted-foreground block">Registered Templates</span>
                        <span className="font-bold text-foreground">{waStatus.templates_registered_count}</span>
                      </div>
                      <div className="p-2.5 rounded-xl bg-muted/40 border border-border">
                        <span className="text-[10px] text-muted-foreground block">Conversations</span>
                        <span className="font-bold text-foreground">{waStatus.total_conversations}</span>
                      </div>
                      <div className="p-2.5 rounded-xl bg-muted/40 border border-border">
                        <span className="text-[10px] text-muted-foreground block">Tracked Messages</span>
                        <span className="font-bold text-foreground">{waStatus.total_messages}</span>
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-2 text-[11px]">
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-border bg-card">
                        <ShieldCheck className={`w-3.5 h-3.5 ${waStatus.verify_token_configured ? "text-emerald-600" : "text-amber-500"}`} />
                        Verify Token: {waStatus.verify_token_configured ? "Configured" : "Missing"}
                      </span>
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-border bg-card">
                        <ShieldCheck className={`w-3.5 h-3.5 ${waStatus.app_secret_configured ? "text-emerald-600" : "text-amber-500"}`} />
                        App Secret HMAC: {waStatus.app_secret_configured ? "Configured" : "Sandbox Fallback"}
                      </span>
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-border bg-card">
                        <ShieldCheck className={`w-3.5 h-3.5 ${waStatus.credentials_configured ? "text-emerald-600" : "text-amber-500"}`} />
                        Cloud Access Token: {waStatus.credentials_configured ? "Configured" : "Pending Meta Approval"}
                      </span>
                    </div>

                    {waStatus.setup_notes.length > 0 && (
                      <div className="p-3 rounded-xl bg-muted/30 border border-border text-[11px] text-muted-foreground space-y-1">
                        {waStatus.setup_notes.map((note, idx) => (
                          <div key={idx}>&bull; {note}</div>
                        ))}
                      </div>
                    )}

                    {waStatus.sandbox_mode && (
                      <div className="p-3.5 rounded-xl border border-border bg-muted/20 space-y-3 text-xs">
                        <p className="font-semibold text-foreground">Sandbox Webhook & Outbound Tester</p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                          <div>
                            <label className="text-[11px] text-muted-foreground block mb-1">Test Phone (E.164)</label>
                            <input
                              type="text"
                              value={waTestPhone}
                              onChange={(e) => setWaTestPhone(e.target.value)}
                              className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                            />
                          </div>
                          <div>
                            <label className="text-[11px] text-muted-foreground block mb-1">Inbound Message Text</label>
                            <input
                              type="text"
                              value={waTestBody}
                              onChange={(e) => setWaTestBody(e.target.value)}
                              className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                            />
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={handleSimulateWhatsAppInbound}
                            disabled={isSubmitting}
                            className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 flex items-center gap-1.5 disabled:opacity-50"
                          >
                            <MessageSquare className="w-3.5 h-3.5" />
                            <span>Simulate Signed Inbound Webhook</span>
                          </button>
                          <button
                            type="button"
                            onClick={handleSendWhatsAppTestTemplate}
                            disabled={isSubmitting}
                            className="px-3.5 py-1.5 rounded-lg text-xs font-semibold border border-border bg-card hover:bg-muted flex items-center gap-1.5 disabled:opacity-50"
                          >
                            <Send className="w-3.5 h-3.5" />
                            <span>Send Test Booking Template</span>
                          </button>
                          <button
                            type="button"
                            onClick={handleTestAiReceptionist}
                            disabled={isSubmitting}
                            className="px-3.5 py-1.5 rounded-lg text-xs font-semibold border border-primary/40 bg-primary/10 text-primary hover:bg-primary/20 flex items-center gap-1.5 disabled:opacity-50"
                          >
                            <Bot className="w-3.5 h-3.5" />
                            <span>Test AI Receptionist Turn</span>
                          </button>
                        </div>
                        {aiTurnResult && (
                          <div className="mt-2 p-3 rounded-lg border border-border bg-card space-y-1.5 text-xs">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-semibold text-foreground">
                                AI Reply ({aiTurnResult.prompt_version})
                              </span>
                              <div className="flex items-center gap-1.5">
                                <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-muted text-muted-foreground">
                                  Tools: {aiTurnResult.tools_used.length > 0 ? aiTurnResult.tools_used.join(", ") : "none"}
                                </span>
                                <span
                                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                                    aiTurnResult.escalated
                                      ? "bg-amber-50 text-amber-700 border border-amber-200"
                                      : "bg-emerald-50 text-emerald-700 border border-emerald-200"
                                  }`}
                                >
                                  {aiTurnResult.escalated ? "Escalated to Staff" : aiTurnResult.guardrail_passed ? "Grounded" : "Fallback"}
                                </span>
                              </div>
                            </div>
                            <p className="whitespace-pre-line text-foreground/90">{aiTurnResult.reply_text || "(AI paused - assigned to human)"}</p>
                          </div>
                        )}
                      </div>
                    )}

                    {waConversations.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="text-xs font-semibold text-foreground">Recent Branch Threads (24h Window Status)</p>
                        <div className="divide-y divide-border border border-border rounded-xl overflow-hidden text-xs">
                          {waConversations.map((c) => (
                            <div key={c.id} className="p-2.5 flex items-center justify-between gap-2 bg-card">
                              <div className="min-w-0">
                                <p className="font-semibold text-foreground truncate">
                                  {c.customer_name || c.wa_phone} ({c.kind})
                                </p>
                                <p className="text-[11px] text-muted-foreground truncate">{c.last_message_preview || "No preview"}</p>
                              </div>
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${
                                  c.is_within_24h_window
                                    ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                                    : "bg-zinc-100 text-zinc-600 border border-zinc-200"
                                }`}
                              >
                                {c.is_within_24h_window ? "24h Window Open" : "Templates Only"}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Tab 5: Clone Settings */}
          {activeTab === "clone" && (
            <div className="space-y-4 max-w-xl">
              <p className="text-xs text-muted-foreground">
                Copy 7-day operating hours and operational policies directly from another branch.
              </p>

              <div className="space-y-2">
                <label className="text-xs font-medium text-foreground">Select Source Branch</label>
                <select
                  value={cloneSourceId}
                  onChange={(e) => setCloneSourceId(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-background"
                >
                  <option value="">-- Choose source branch --</option>
                  {branches
                    .filter((b) => b.id !== selectedBranch.id)
                    .map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name} ({b.city})
                      </option>
                    ))}
                </select>
              </div>

              <button
                onClick={handleCloneSettings}
                disabled={!cloneSourceId || isSubmitting}
                className="px-5 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-1.5 disabled:opacity-50"
              >
                <Copy className="w-3.5 h-3.5" />
                <span>Clone Hours & Policies</span>
              </button>
            </div>
          )}
        </div>
      )}

      {/* Modal to create new branch */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="bg-card border border-border rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-xl">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <h3 className="font-bold text-sm">Add New Salon Branch</h3>
              <button
                onClick={() => setShowCreateModal(false)}
                className="text-muted-foreground hover:text-foreground text-xs"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleCreateBranch} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="font-medium">Branch Name</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. South Extension Salon"
                    value={newBranchData.name}
                    onChange={(e) => setNewBranchData({ ...newBranchData, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                  />
                </div>
                <div className="space-y-1">
                  <label className="font-medium">Code (Identifier)</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. DEL-01"
                    value={newBranchData.code}
                    onChange={(e) => setNewBranchData({ ...newBranchData, code: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background uppercase"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label className="font-medium">Address</label>
                <input
                  type="text"
                  required
                  placeholder="Street and building"
                  value={newBranchData.address}
                  onChange={(e) => setNewBranchData({ ...newBranchData, address: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="font-medium">City</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. New Delhi"
                    value={newBranchData.city}
                    onChange={(e) => setNewBranchData({ ...newBranchData, city: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                  />
                </div>
                <div className="space-y-1">
                  <label className="font-medium">Phone</label>
                  <input
                    type="text"
                    required
                    placeholder="+91 98765 43210"
                    value={newBranchData.phone}
                    onChange={(e) => setNewBranchData({ ...newBranchData, phone: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label className="font-medium">Timezone</label>
                <input
                  type="text"
                  required
                  value={newBranchData.timezone}
                  onChange={(e) => setNewBranchData({ ...newBranchData, timezone: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                />
              </div>

              <div className="space-y-1">
                <label className="font-medium">Clone Settings & Policies From (Optional)</label>
                <select
                  value={newBranchData.clone_from_branch_id}
                  onChange={(e) =>
                    setNewBranchData({ ...newBranchData, clone_from_branch_id: e.target.value })
                  }
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                >
                  <option value="">-- Start with standard default hours & policies --</option>
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.city})
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-4 py-2 rounded-xl border border-border text-foreground hover:bg-muted"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="px-4 py-2 rounded-xl bg-primary text-primary-foreground font-semibold hover:bg-primary/90"
                >
                  Create Branch
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      <ConfirmDialog
        isOpen={showDeleteModal}
        onClose={() => setShowDeleteModal(false)}
        onConfirm={handleDeleteBranch}
        isLoading={isSubmitting}
        variant="destructive"
        title="Delete Salon Branch"
        description={
          selectedBranch
            ? `Are you sure you want to delete '${selectedBranch.name}' (${selectedBranch.code})? Historical appointments and records will be archived, and the branch will no longer accept bookings.`
            : ""
        }
        confirmText="Delete Branch"
      />
    </div>
  );
}
