"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { Dialog } from "@/components/ui/dialog";
import {
  Sparkles,
  Users,
  Megaphone,
  Play,
  Save,
  Plus,
  CheckCircle2,
  AlertCircle,
  Pause,
  XCircle,
  ShieldCheck,
  Clock,
  Eye,
  BarChart3,
  Edit3,
  Send,
  ThumbsUp,
  ThumbsDown,
  Tag,
  X,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

interface RetentionRuleItem {
  id: string;
  rule_type: string;
  name: string;
  is_enabled: boolean;
  template_key: string;
  cooldown_days: number;
  segment_id?: string | null;
  config: Record<string, any>;
  last_run_at?: string | null;
}

interface CustomerSegmentItem {
  id: string;
  name: string;
  description?: string | null;
  segment_key?: string | null;
  is_system: boolean;
  criteria: {
    match_mode: "all" | "any";
    rules: { field: string; op: string; value: any }[];
  };
}

interface SegmentPreviewResult {
  total_matched: number;
  eligible_opted_in_count: number;
  excluded_opt_out_count: number;
  sample: {
    customer_id: string;
    full_name: string;
    masked_phone: string;
    marketing_opt_in: boolean;
    whatsapp_opt_in: boolean;
    total_spend: string | number;
    last_visit_at?: string | null;
  }[];
}

interface PricingRuleItem {
  id: string;
  name: string;
  rule_type: string;
  adjustment_type: string;
  adjustment_value: string | number;
  max_adjustment?: string | number | null;
  conditions?: Record<string, any>;
  is_active: boolean;
}

interface CampaignItem {
  id: string;
  segment_id?: string | null;
  name: string;
  description?: string | null;
  campaign_type: string;
  template_key: string;
  template_vars?: Record<string, any>;
  pricing_rule_id?: string | null;
  offer_details?: Record<string, any>;
  schedule_at: string;
  status: string;
  approval_status: string;
  approval_note?: string | null;
  stats: Record<string, any>;
}

interface CampaignPreviewData {
  campaign_id: string;
  template_key: string;
  rendered_message_preview: string;
  audience_matched: number;
  eligible_opted_in: number;
  excluded_opt_out: number;
  sample_recipients: {
    customer_id: string;
    full_name: string;
    masked_phone: string;
    total_spend: string | number;
  }[];
  validated_offer: Record<string, any>;
}

interface CampaignAnalyticsData {
  campaign_id: string;
  status: string;
  approval_status: string;
  total_recipients: number;
  sent: number;
  delivered: number;
  read: number;
  failed: number;
  skipped_opt_out: number;
  skipped_freq_cap: number;
  booked_after_count: number;
  delivery_rate_pct: number;
  read_rate_pct: number;
}

export default function MarketingRetentionPage() {
  const { token, hasPermission } = useAuth();
  const { activeBranch } = useBranch();

  const canManageMarketing = hasPermission("marketing.manage");
  const canApproveMarketing = hasPermission("marketing.approve");

  const [activeTab, setActiveTab] = useState<"rules" | "segments" | "campaigns">("rules");
  const [statusMsg, setStatusMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [rejectModalCampaignId, setRejectModalCampaignId] = useState<string | null>(null);
  const [rejectNoteInput, setRejectNoteInput] = useState("");

  const [rules, setRules] = useState<RetentionRuleItem[]>([]);
  const [segments, setSegments] = useState<CustomerSegmentItem[]>([]);
  const [campaigns, setCampaigns] = useState<CampaignItem[]>([]);
  const [pricingRules, setPricingRules] = useState<PricingRuleItem[]>([]);

  // Segment Builder / Preview State
  const [newSegName, setNewSegName] = useState("");
  const [ruleField, setRuleField] = useState("last_visit_days_ago");
  const [ruleOp, setRuleOp] = useState(">=");
  const [ruleValue, setRuleValue] = useState("60");
  const [previewResult, setPreviewResult] = useState<SegmentPreviewResult | null>(null);

  // Campaign Form & Inspection State
  const [editingCampaignId, setEditingCampaignId] = useState<string | null>(null);
  const [campName, setCampName] = useState("");
  const [campDescription, setCampDescription] = useState("");
  const [campType, setCampType] = useState<"festive_offer" | "inactive_winback" | "repeat_service_reminder" | "birthday_offer">("festive_offer");
  const [campSegmentId, setCampSegmentId] = useState("");
  const [campOfferText, setCampOfferText] = useState("20% privilege on hair & skin rituals this week");
  const [campScheduleAt, setCampScheduleAt] = useState("");
  const [offerMode, setOfferMode] = useState<"none" | "existing_rule" | "new_promo">("none");
  const [selectedPricingRuleId, setSelectedPricingRuleId] = useState("");
  const [promoCode, setPromoCode] = useState("");
  const [discountType, setDiscountType] = useState<"percent" | "fixed">("percent");
  const [discountValue, setDiscountValue] = useState("15");
  const [maxDiscount, setMaxDiscount] = useState("500");
  const [minSubtotal, setMinSubtotal] = useState("");
  const [validFrom, setValidFrom] = useState("");
  const [validTo, setValidTo] = useState("");
  const [submitForApproval, setSubmitForApproval] = useState(true);

  const [campPreview, setCampPreview] = useState<CampaignPreviewData | null>(null);
  const [campAnalytics, setCampAnalytics] = useState<CampaignAnalyticsData | null>(null);

  const loadAll = useCallback(async () => {
    if (!token || !canManageMarketing) return;
    const branchParam = activeBranch ? `?branch_id=${activeBranch.id}` : "";
    try {
      const [rRes, sRes, cRes, pRes] = await Promise.all([
        fetch(`${API_BASE_URL}/marketing/retention-rules${branchParam}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/marketing/segments${branchParam}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/marketing/campaigns${branchParam}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/marketing/pricing-rules${branchParam}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ]);
      if (rRes.ok) setRules(await rRes.json());
      if (sRes.ok) {
        const sData = await sRes.json();
        setSegments(sData);
        if (!campSegmentId && sData.length > 0) setCampSegmentId(sData[0].id);
      }
      if (cRes.ok) setCampaigns(await cRes.json());
      if (pRes.ok) setPricingRules(await pRes.json());
    } catch {
      setStatusMsg({ type: "error", text: "Failed to load retention automation settings." });
    }
  }, [token, canManageMarketing, activeBranch, campSegmentId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleRuleToggle = (ruleType: string, nextVal: boolean) => {
    setRules((prev) =>
      prev.map((r) => (r.rule_type === ruleType ? { ...r, is_enabled: nextVal } : r))
    );
  };

  const handleRuleFieldChange = (ruleType: string, key: string, value: any, isRoot = false) => {
    setRules((prev) =>
      prev.map((r) => {
        if (r.rule_type !== ruleType) return r;
        if (isRoot) return { ...r, [key]: value };
        return { ...r, config: { ...r.config, [key]: value } };
      })
    );
  };

  const handleSaveRule = async (rule: RetentionRuleItem) => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/retention-rules/${rule.rule_type}`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          is_enabled: rule.is_enabled,
          cooldown_days: Number(rule.cooldown_days) || 0,
          segment_id: rule.segment_id || null,
          config: rule.config,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.error?.message || err?.detail || "Failed to save retention rule.");
      }
      setStatusMsg({ type: "success", text: `Saved '${rule.name}' configuration.` });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleRunRetentionNow = async () => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const qs = activeBranch ? `?branch_id=${activeBranch.id}` : "";
      const res = await fetch(`${API_BASE_URL}/marketing/retention-rules/run${qs}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to run retention automation.");
      const data = await res.json();
      setStatusMsg({
        type: "success",
        text: `Evaluated ${data.evaluated_rules} enabled rule(s): ${data.notifications_sent} sent, ${data.skipped_opt_out} opt-outs skipped, ${data.skipped_freq_cap} frequency-capped, ${data.skipped_quiet_hours} quiet-hours deferred.`,
      });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const buildCriteriaPayload = () => {
    let parsedVal: any = ruleValue;
    if (["has_wallet_balance", "birthday_month", "marketing_opt_in"].includes(ruleField)) {
      parsedVal = ruleValue.toLowerCase() === "true";
    } else if (["last_visit_days_ago", "new_customer_days", "visits_count_90d", "total_spend"].includes(ruleField)) {
      parsedVal = Number(ruleValue) || 0;
    }
    return {
      match_mode: "all",
      rules: [{ field: ruleField, op: ruleOp, value: parsedVal }],
    };
  };

  const handlePreviewSegment = async (criteriaOverride?: any) => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/segments/preview`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          criteria: criteriaOverride || buildCriteriaPayload(),
          limit: 10,
        }),
      });
      if (!res.ok) throw new Error("Failed to preview customer segment.");
      setPreviewResult(await res.json());
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCreateSegment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !newSegName.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/segments`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          name: newSegName.trim(),
          criteria: buildCriteriaPayload(),
        }),
      });
      if (!res.ok) throw new Error("Failed to create segment.");
      setNewSegName("");
      setStatusMsg({ type: "success", text: "Created dynamic customer segment." });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const extractErrorMessage = async (res: Response, fallback: string) => {
    try {
      const errData = await res.json();
      if (typeof errData?.detail === "string") return errData.detail;
      if (errData?.detail?.message) return errData.detail.message;
      if (Array.isArray(errData?.detail)) return errData.detail.map((d: any) => d.msg).join(", ");
    } catch {
      // ignore json parse failures
    }
    return fallback;
  };

  const resetCampaignForm = () => {
    setEditingCampaignId(null);
    setCampName("");
    setCampDescription("");
    setCampType("festive_offer");
    setCampOfferText("20% privilege on hair & skin rituals this week");
    setCampScheduleAt("");
    setOfferMode("none");
    setSelectedPricingRuleId("");
    setPromoCode("");
    setDiscountType("percent");
    setDiscountValue("15");
    setMaxDiscount("500");
    setMinSubtotal("");
    setValidFrom("");
    setValidTo("");
    setSubmitForApproval(true);
  };

  const handleStartEditCampaign = (c: CampaignItem) => {
    setEditingCampaignId(c.id);
    setCampName(c.name);
    setCampDescription(c.description || "");
    setCampType((c.campaign_type as any) || "festive_offer");
    setCampSegmentId(c.segment_id || "");
    setCampOfferText(c.template_vars?.offer_text || "");
    if (c.schedule_at) {
      const dt = new Date(c.schedule_at);
      const localIso = new Date(dt.getTime() - dt.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
      setCampScheduleAt(localIso);
    } else {
      setCampScheduleAt("");
    }
    if (c.pricing_rule_id && !c.offer_details?.promo_code) {
      setOfferMode("existing_rule");
      setSelectedPricingRuleId(c.pricing_rule_id);
    } else if (c.offer_details && Object.keys(c.offer_details).length > 0) {
      setOfferMode("new_promo");
      setPromoCode(c.offer_details.promo_code || "");
      setDiscountType(c.offer_details.discount_type === "fixed" ? "fixed" : "percent");
      setDiscountValue(String(c.offer_details.discount_value ?? "15"));
      setMaxDiscount(c.offer_details.max_discount ? String(c.offer_details.max_discount) : "");
      setMinSubtotal(c.offer_details.min_subtotal ? String(c.offer_details.min_subtotal) : "");
      setValidFrom(c.offer_details.valid_from || "");
      setValidTo(c.offer_details.valid_to || "");
    } else {
      setOfferMode("none");
    }
  };

  const handleSaveCampaign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !campName.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const payload: Record<string, any> = {
        branch_id: activeBranch?.id || null,
        segment_id: campSegmentId || null,
        name: campName.trim(),
        description: campDescription.trim() || null,
        campaign_type: campType,
        template_key: campType,
        offer_text: campOfferText.trim(),
        schedule_at: campScheduleAt ? new Date(campScheduleAt).toISOString() : null,
      };
      if (offerMode === "existing_rule" && selectedPricingRuleId) {
        payload.pricing_rule_id = selectedPricingRuleId;
      } else if (offerMode === "new_promo") {
        payload.offer = {
          promo_code: promoCode.trim() ? promoCode.trim().toUpperCase() : null,
          discount_type: discountType,
          discount_value: Number(discountValue),
          max_discount: maxDiscount ? Number(maxDiscount) : null,
          min_subtotal: minSubtotal ? Number(minSubtotal) : null,
          valid_from: validFrom || null,
          valid_to: validTo || null,
        };
      }
      if (!editingCampaignId) {
        payload.submit_for_approval = submitForApproval;
      }

      const url = editingCampaignId
        ? `${API_BASE_URL}/marketing/campaigns/${editingCampaignId}`
        : `${API_BASE_URL}/marketing/campaigns`;
      const res = await fetch(url, {
        method: editingCampaignId ? "PUT" : "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error(await extractErrorMessage(res, "Failed to save campaign."));
      }
      setStatusMsg({
        type: "success",
        text: editingCampaignId
          ? "Updated campaign (pending approval before sending)."
          : submitForApproval
          ? "Created campaign and submitted for owner approval."
          : "Saved campaign draft.",
      });
      resetCampaignForm();
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCampaignApproval = async (
    id: string,
    action: "submit" | "approve" | "reject",
    explicitNote?: string
  ) => {
    if (!token) return;
    if (action === "reject" && explicitNote === undefined) {
      setRejectNoteInput("");
      setRejectModalCampaignId(id);
      return;
    }
    setBusy(true);
    setStatusMsg(null);
    try {
      const note = action === "reject" ? explicitNote?.trim() || undefined : undefined;
      const res = await fetch(`${API_BASE_URL}/marketing/campaigns/${id}/${action}`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: action === "submit" ? undefined : JSON.stringify({ note }),
      });
      if (!res.ok) {
        throw new Error(await extractErrorMessage(res, `Failed to ${action} campaign.`));
      }
      setStatusMsg({
        type: "success",
        text:
          action === "approve"
            ? "Campaign approved & scheduled for delivery."
            : action === "reject"
            ? "Campaign rejected."
            : "Campaign submitted for approval.",
      });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewCampaign = async (id: string) => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/campaigns/${id}/preview`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error(await extractErrorMessage(res, "Failed to generate campaign preview."));
      }
      setCampPreview(await res.json());
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleViewAnalytics = async (id: string) => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/campaigns/${id}/analytics`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error(await extractErrorMessage(res, "Failed to load campaign analytics."));
      }
      setCampAnalytics(await res.json());
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCampaignAction = async (id: string, nextStatus: "paused" | "cancelled" | "scheduled") => {
    if (!token) return;
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/campaigns/${id}/status`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (!res.ok) throw new Error(await extractErrorMessage(res, "Failed to update campaign status."));
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleProcessCampaignsNow = async () => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/marketing/campaigns/process`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to process scheduled campaigns.");
      const data = await res.json();
      setStatusMsg({
        type: "success",
        text: `Processed ${data.campaigns_processed} campaign(s): ${data.sent} sent, ${data.skipped_opt_out} opted-out skipped, ${data.skipped_freq_cap} freq-capped.`,
      });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  if (!canManageMarketing) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        You need <code>marketing.manage</code> permission to configure customer segments and retention rules.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Customer Retention & Segments
          </h1>
          <p className="text-sm text-muted-foreground">
            Consent-first repeat reminders, inactive win-back, birthday privileges, and post-treatment follow-ups.
          </p>
        </div>

        <div className="flex items-center gap-2 bg-muted/40 p-1 rounded-xl border border-border">
          {[
            { id: "rules", label: "Retention Rules", icon: Sparkles },
            { id: "segments", label: "Segments", icon: Users },
            { id: "campaigns", label: "Campaigns", icon: Megaphone },
          ].map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id as any)}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                  activeTab === tab.id
                    ? "bg-card text-foreground shadow-sm border border-border"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {statusMsg && (
        <div
          className={`p-3.5 rounded-xl border text-xs flex items-center gap-2 ${
            statusMsg.type === "success"
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : "bg-red-50 border-red-200 text-red-800"
          }`}
        >
          {statusMsg.type === "success" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertCircle className="w-4 h-4 shrink-0" />
          )}
          <span>{statusMsg.text}</span>
        </div>
      )}

      {activeTab === "rules" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-4 p-4 rounded-2xl border border-border bg-card">
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>
                Marketing rules automatically honor customer <strong>opt-ins</strong>, branch{" "}
                <strong>quiet hours (21:00–09:00)</strong>, future bookings, and weekly caps (max 2/week).
              </span>
            </div>
            <button
              onClick={handleRunRetentionNow}
              disabled={busy}
              className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:bg-primary/90 flex items-center gap-1.5 shrink-0 disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              <span>Run Retention Check</span>
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {rules.map((rule) => (
              <div
                key={rule.id}
                className="p-5 rounded-2xl border border-border bg-card space-y-4 shadow-xs"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-foreground">{rule.name}</h3>
                    <p className="text-[11px] text-muted-foreground mt-0.5">
                      Template: <code>{rule.template_key}</code> • Type: <code>{rule.rule_type}</code>
                    </p>
                  </div>
                  <label className="inline-flex items-center gap-2 cursor-pointer text-xs font-semibold">
                    <input
                      type="checkbox"
                      checked={rule.is_enabled}
                      onChange={(e) => handleRuleToggle(rule.rule_type, e.target.checked)}
                      className="rounded border-border"
                    />
                    <span className={rule.is_enabled ? "text-emerald-700" : "text-muted-foreground"}>
                      {rule.is_enabled ? "Enabled" : "Disabled"}
                    </span>
                  </label>
                </div>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="block text-[11px] text-muted-foreground mb-1">
                      Cooldown (Days)
                    </label>
                    <input
                      type="number"
                      min={0}
                      max={365}
                      value={rule.cooldown_days}
                      onChange={(e) =>
                        handleRuleFieldChange(rule.rule_type, "cooldown_days", e.target.value, true)
                      }
                      className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                    />
                  </div>

                  {rule.rule_type === "post_treatment_followup" && (
                    <div>
                      <label className="block text-[11px] text-muted-foreground mb-1">
                        Follow-Up Delay (Hours)
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={168}
                        value={rule.config.delay_hours ?? 24}
                        onChange={(e) =>
                          handleRuleFieldChange(rule.rule_type, "delay_hours", Number(e.target.value))
                        }
                        className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                      />
                    </div>
                  )}

                  {rule.rule_type === "repeat_service" && (
                    <div>
                      <label className="block text-[11px] text-muted-foreground mb-1">
                        Lead Days Before Due
                      </label>
                      <input
                        type="number"
                        min={0}
                        max={30}
                        value={rule.config.lead_days_before_due ?? 3}
                        onChange={(e) =>
                          handleRuleFieldChange(
                            rule.rule_type,
                            "lead_days_before_due",
                            Number(e.target.value)
                          )
                        }
                        className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                      />
                    </div>
                  )}

                  {rule.rule_type === "inactive_winback" && (
                    <div>
                      <label className="block text-[11px] text-muted-foreground mb-1">
                        Inactive Days Threshold
                      </label>
                      <input
                        type="number"
                        min={7}
                        max={365}
                        value={rule.config.inactive_days ?? 60}
                        onChange={(e) =>
                          handleRuleFieldChange(rule.rule_type, "inactive_days", Number(e.target.value))
                        }
                        className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                      />
                    </div>
                  )}

                  {rule.rule_type === "birthday_campaign" && (
                    <div>
                      <label className="block text-[11px] text-muted-foreground mb-1">
                        Days Before Birthday
                      </label>
                      <input
                        type="number"
                        min={0}
                        max={14}
                        value={rule.config.days_before ?? 0}
                        onChange={(e) =>
                          handleRuleFieldChange(rule.rule_type, "days_before", Number(e.target.value))
                        }
                        className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                      />
                    </div>
                  )}
                </div>

                {(rule.rule_type === "inactive_winback" || rule.rule_type === "birthday_campaign") && (
                  <div className="text-xs">
                    <label className="block text-[11px] text-muted-foreground mb-1">Offer Message</label>
                    <input
                      type="text"
                      value={rule.config.offer_text ?? ""}
                      onChange={(e) =>
                        handleRuleFieldChange(rule.rule_type, "offer_text", e.target.value)
                      }
                      className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                    />
                  </div>
                )}

                <div className="flex items-center justify-between pt-2 border-t border-border text-[11px] text-muted-foreground">
                  <span className="flex items-center gap-1">
                    <Clock className="w-3.5 h-3.5" />
                    Last run: {rule.last_run_at ? new Date(rule.last_run_at).toLocaleString() : "Never"}
                  </span>
                  <button
                    onClick={() => handleSaveRule(rule)}
                    disabled={busy}
                    className="px-3 py-1.5 rounded-lg border border-border bg-background hover:bg-muted text-foreground font-semibold flex items-center gap-1.5"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>Save Rule</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === "segments" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 space-y-4">
            <div className="p-5 rounded-2xl border border-border bg-card space-y-4">
              <h3 className="font-semibold text-foreground">Segment Builder & Privacy-Safe Preview</h3>
              <form onSubmit={handleCreateSegment} className="space-y-3 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                  <select
                    value={ruleField}
                    onChange={(e) => setRuleField(e.target.value)}
                    className="px-3 py-2 rounded-lg border border-border bg-background"
                  >
                    <option value="last_visit_days_ago">Days Since Last Visit</option>
                    <option value="total_spend">Total Completed Spend (₹)</option>
                    <option value="visits_count_90d">Completed Visits (90d)</option>
                    <option value="new_customer_days">Customer Age (Days)</option>
                    <option value="has_wallet_balance">Has Wallet Balance</option>
                    <option value="birthday_month">Birthday This Month</option>
                    <option value="visited_service_category">Visited Service Category</option>
                  </select>
                  <select
                    value={ruleOp}
                    onChange={(e) => setRuleOp(e.target.value)}
                    className="px-3 py-2 rounded-lg border border-border bg-background"
                  >
                    <option value=">=">&gt;=</option>
                    <option value="<=">&lt;=</option>
                    <option value="=">=</option>
                    <option value="!=">!=</option>
                  </select>
                  <input
                    type="text"
                    value={ruleValue}
                    onChange={(e) => setRuleValue(e.target.value)}
                    placeholder="Value (e.g. 60 or true)"
                    className="px-3 py-2 rounded-lg border border-border bg-background"
                  />
                  <button
                    type="button"
                    onClick={() => handlePreviewSegment()}
                    disabled={busy}
                    className="px-3 py-2 rounded-lg border border-border bg-muted hover:bg-muted/80 font-semibold"
                  >
                    Preview Audience
                  </button>
                </div>

                <div className="flex gap-2">
                  <input
                    type="text"
                    value={newSegName}
                    onChange={(e) => setNewSegName(e.target.value)}
                    placeholder="New segment name (e.g. VIP Hair Ritual Guests)"
                    className="flex-1 px-3 py-2 rounded-lg border border-border bg-background"
                  />
                  <button
                    type="submit"
                    disabled={busy || !newSegName.trim()}
                    className="px-4 py-2 rounded-lg bg-primary text-primary-foreground font-semibold flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Save Segment</span>
                  </button>
                </div>
              </form>

              {previewResult && (
                <div className="pt-3 border-t border-border space-y-3 text-xs">
                  <div className="flex flex-wrap gap-3">
                    <span className="px-2.5 py-1 rounded-full bg-muted font-semibold">
                      Matched: {previewResult.total_matched}
                    </span>
                    <span className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-semibold">
                      Opted-In Eligible: {previewResult.eligible_opted_in_count}
                    </span>
                    <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-semibold">
                      Opt-Out Excluded: {previewResult.excluded_opt_out_count}
                    </span>
                  </div>
                  <div className="border border-border rounded-xl overflow-hidden divide-y divide-border">
                    {previewResult.sample.length === 0 ? (
                      <p className="p-3 text-muted-foreground">No opted-in clients match these criteria.</p>
                    ) : (
                      previewResult.sample.map((s) => (
                        <div key={s.customer_id} className="p-2.5 flex items-center justify-between">
                          <div>
                            <p className="font-semibold text-foreground">{s.full_name}</p>
                            <p className="text-[11px] text-muted-foreground">{s.masked_phone}</p>
                          </div>
                          <span className="font-semibold text-foreground">₹{s.total_spend}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="p-5 rounded-2xl border border-border bg-card space-y-3">
            <h3 className="font-semibold text-foreground">Saved Segments ({segments.length})</h3>
            <div className="space-y-2 text-xs">
              {segments.map((seg) => (
                <div key={seg.id} className="p-3 rounded-xl border border-border bg-background space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{seg.name}</span>
                    {seg.is_system && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] bg-muted text-muted-foreground font-semibold">
                        Preset
                      </span>
                    )}
                  </div>
                  {seg.description && <p className="text-[11px] text-muted-foreground">{seg.description}</p>}
                  <button
                    type="button"
                    onClick={() => handlePreviewSegment(seg.criteria)}
                    className="text-[11px] font-semibold text-primary hover:underline"
                  >
                    Preview audience
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {activeTab === "campaigns" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <form
              onSubmit={handleSaveCampaign}
              className="p-5 rounded-2xl border border-border bg-card space-y-3 text-xs h-fit"
            >
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-sm text-foreground">
                  {editingCampaignId ? "Edit Campaign" : "Create Marketing Campaign"}
                </h3>
                {editingCampaignId && (
                  <button
                    type="button"
                    onClick={resetCampaignForm}
                    className="text-[11px] font-semibold text-muted-foreground hover:text-foreground"
                  >
                    Cancel edit
                  </button>
                )}
              </div>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">Campaign Name</label>
                <input
                  type="text"
                  value={campName}
                  onChange={(e) => setCampName(e.target.value)}
                  placeholder="Festive Hair Spa Privilege"
                  required
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                />
              </div>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">Description (Optional)</label>
                <input
                  type="text"
                  value={campDescription}
                  onChange={(e) => setCampDescription(e.target.value)}
                  placeholder="Targeted weekend retention promotion"
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                />
              </div>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">WhatsApp Template</label>
                <select
                  value={campType}
                  onChange={(e) => setCampType(e.target.value as any)}
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                >
                  <option value="festive_offer">Festive Offer (`festive_offer`)</option>
                  <option value="inactive_winback">Inactive Win-Back (`inactive_winback`)</option>
                  <option value="repeat_service_reminder">Repeat Service Reminder (`repeat_service_reminder`)</option>
                  <option value="birthday_offer">Birthday Privilege (`birthday_offer`)</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">Target Audience Segment</label>
                <select
                  value={campSegmentId}
                  onChange={(e) => setCampSegmentId(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                >
                  <option value="">All Opted-In Customers</option>
                  {segments.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">Schedule Date & Time</label>
                <input
                  type="datetime-local"
                  value={campScheduleAt}
                  onChange={(e) => setCampScheduleAt(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                />
              </div>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">Template Offer Copy</label>
                <textarea
                  rows={2}
                  value={campOfferText}
                  onChange={(e) => setCampOfferText(e.target.value)}
                  required
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                />
              </div>

              <div className="pt-2 border-t border-border space-y-2.5">
                <label className="block text-[11px] font-semibold text-foreground">
                  Approved Pricing / Promo Rule (Server Validated)
                </label>
                <select
                  value={offerMode}
                  onChange={(e) => setOfferMode(e.target.value as any)}
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                >
                  <option value="none">Informational Only (No Promo Discount)</option>
                  <option value="existing_rule">Link Existing Pricing Rule</option>
                  <option value="new_promo">Create Campaign Promo Rule (Enforces Max Cap)</option>
                </select>

                {offerMode === "existing_rule" && (
                  <select
                    value={selectedPricingRuleId}
                    onChange={(e) => setSelectedPricingRuleId(e.target.value)}
                    required
                    className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                  >
                    <option value="">Select approved pricing rule...</option>
                    {pricingRules.map((pr) => (
                      <option key={pr.id} value={pr.id}>
                        {pr.name} ({pr.adjustment_type === "percent" ? `${pr.adjustment_value}%` : `₹${pr.adjustment_value}`})
                      </option>
                    ))}
                  </select>
                )}

                {offerMode === "new_promo" && (
                  <div className="p-3 rounded-xl border border-border bg-muted/30 space-y-2">
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Promo Code</label>
                        <input
                          type="text"
                          value={promoCode}
                          onChange={(e) => setPromoCode(e.target.value)}
                          placeholder="FESTIVE15"
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background uppercase"
                        />
                      </div>
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Discount Type</label>
                        <select
                          value={discountType}
                          onChange={(e) => setDiscountType(e.target.value as any)}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        >
                          <option value="percent">Percent (%)</option>
                          <option value="fixed">Fixed (₹)</option>
                        </select>
                      </div>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Value</label>
                        <input
                          type="number"
                          min="1"
                          step="0.01"
                          value={discountValue}
                          onChange={(e) => setDiscountValue(e.target.value)}
                          required
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        />
                      </div>
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Max ₹ Cap</label>
                        <input
                          type="number"
                          min="1"
                          step="0.01"
                          value={maxDiscount}
                          onChange={(e) => setMaxDiscount(e.target.value)}
                          placeholder="500"
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        />
                      </div>
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Min Bill ₹</label>
                        <input
                          type="number"
                          min="0"
                          step="1"
                          value={minSubtotal}
                          onChange={(e) => setMinSubtotal(e.target.value)}
                          placeholder="1000"
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        />
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Valid From</label>
                        <input
                          type="date"
                          value={validFrom}
                          onChange={(e) => setValidFrom(e.target.value)}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        />
                      </div>
                      <div>
                        <label className="block text-[10px] text-muted-foreground mb-0.5">Valid To</label>
                        <input
                          type="date"
                          value={validTo}
                          onChange={(e) => setValidTo(e.target.value)}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {!editingCampaignId && (
                <label className="flex items-center gap-2 pt-1 text-[11px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={submitForApproval}
                    onChange={(e) => setSubmitForApproval(e.target.checked)}
                    className="rounded border-border"
                  />
                  <span>Submit immediately for owner approval</span>
                </label>
              )}

              <button
                type="submit"
                disabled={busy}
                className="w-full py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold hover:bg-primary/90 disabled:opacity-50"
              >
                {editingCampaignId ? "Update Campaign" : submitForApproval ? "Save & Submit for Approval" : "Save as Draft"}
              </button>
            </form>

            <div className="lg:col-span-2 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-foreground text-sm">Campaign Approval Queue & Delivery</h3>
                <button
                  type="button"
                  onClick={handleProcessCampaignsNow}
                  disabled={busy}
                  className="px-3.5 py-1.5 rounded-lg border border-border bg-card hover:bg-muted text-xs font-semibold flex items-center gap-1.5"
                >
                  <Play className="w-3.5 h-3.5" />
                  <span>Process Due Approved Campaigns</span>
                </button>
              </div>
              <div className="space-y-2.5 text-xs">
                {campaigns.length === 0 ? (
                  <div className="p-6 rounded-2xl border border-border bg-card text-center text-muted-foreground">
                    No marketing campaigns created yet.
                  </div>
                ) : (
                  campaigns.map((c) => (
                    <div
                      key={c.id}
                      className="p-4 rounded-2xl border border-border bg-card space-y-2.5"
                    >
                      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-sm text-foreground">{c.name}</span>
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-muted">
                              {c.status}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                                c.approval_status === "approved"
                                  ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                                  : c.approval_status === "rejected"
                                  ? "bg-red-50 text-red-800 border-red-200"
                                  : "bg-amber-50 text-amber-800 border-amber-200"
                              }`}
                            >
                              {c.approval_status.replace("_", " ")}
                            </span>
                            {c.offer_details?.promo_code && (
                              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-primary/10 text-primary flex items-center gap-1">
                                <Tag className="w-2.5 h-2.5" />
                                {c.offer_details.promo_code}
                              </span>
                            )}
                          </div>
                          {c.description && <p className="text-[11px] text-muted-foreground">{c.description}</p>}
                          <p className="text-[11px] text-muted-foreground">
                            Scheduled: {new Date(c.schedule_at).toLocaleString()} • Sent: {c.stats.sent ?? 0} •
                            Opt-Out Skipped: {c.stats.skipped_opt_out ?? 0} • Freq-Capped:{" "}
                            {c.stats.skipped_freq_cap ?? 0}
                          </p>
                          {c.approval_note && (
                            <p className="text-[11px] text-amber-800">Note: {c.approval_note}</p>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => handlePreviewCampaign(c.id)}
                            className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                          >
                            <Eye className="w-3 h-3" /> Preview
                          </button>
                          <button
                            type="button"
                            onClick={() => handleViewAnalytics(c.id)}
                            className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                          >
                            <BarChart3 className="w-3 h-3" /> Analytics
                          </button>

                          {["draft", "pending_approval", "paused", "scheduled"].includes(c.status) && (
                            <button
                              type="button"
                              onClick={() => handleStartEditCampaign(c)}
                              className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                            >
                              <Edit3 className="w-3 h-3" /> Edit
                            </button>
                          )}

                          {(c.status === "draft" || c.approval_status === "rejected") && (
                            <button
                              type="button"
                              onClick={() => handleCampaignApproval(c.id, "submit")}
                              className="px-2.5 py-1 rounded-lg border border-primary/30 text-primary hover:bg-primary/5 flex items-center gap-1 font-semibold"
                            >
                              <Send className="w-3 h-3" /> Submit
                            </button>
                          )}

                          {canApproveMarketing && c.approval_status === "pending_approval" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleCampaignApproval(c.id, "approve")}
                                className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 flex items-center gap-1 font-semibold"
                              >
                                <ThumbsUp className="w-3 h-3" /> Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => handleCampaignApproval(c.id, "reject")}
                                className="px-2.5 py-1 rounded-lg border border-red-200 text-red-700 hover:bg-red-50 flex items-center gap-1 font-semibold"
                              >
                                <ThumbsDown className="w-3 h-3" /> Reject
                              </button>
                            </>
                          )}

                          {c.status === "scheduled" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleCampaignAction(c.id, "paused")}
                                className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                              >
                                <Pause className="w-3 h-3" /> Pause
                              </button>
                              <button
                                type="button"
                                onClick={() => handleCampaignAction(c.id, "cancelled")}
                                className="px-2.5 py-1 rounded-lg border border-red-200 text-red-700 hover:bg-red-50 flex items-center gap-1"
                              >
                                <XCircle className="w-3 h-3" /> Cancel
                              </button>
                            </>
                          )}

                          {c.status === "paused" && c.approval_status === "approved" && (
                            <button
                              type="button"
                              onClick={() => handleCampaignAction(c.id, "scheduled")}
                              className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted font-semibold"
                            >
                              Resume
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          {campPreview && (
            <div className="p-5 rounded-2xl border border-primary/30 bg-card space-y-4 text-xs">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Eye className="w-4 h-4 text-primary" />
                  <h4 className="font-semibold text-sm text-foreground">
                    Campaign Template & Audience Preview (`{campPreview.template_key}`)
                  </h4>
                </div>
                <button
                  type="button"
                  onClick={() => setCampPreview(null)}
                  className="p-1 rounded-lg hover:bg-muted text-muted-foreground"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <p className="text-[11px] font-semibold text-muted-foreground">Rendered WhatsApp Message</p>
                  <div className="p-3.5 rounded-xl bg-emerald-50/60 border border-emerald-200 text-foreground whitespace-pre-wrap">
                    {campPreview.rendered_message_preview}
                  </div>
                  {Object.keys(campPreview.validated_offer || {}).length > 0 && (
                    <div className="p-2.5 rounded-lg bg-muted/50 border border-border text-[11px]">
                      Validated Offer:{" "}
                      {campPreview.validated_offer.promo_code ? `${campPreview.validated_offer.promo_code} • ` : ""}
                      {campPreview.validated_offer.discount_type === "percent"
                        ? `${campPreview.validated_offer.discount_value}% off`
                        : `₹${campPreview.validated_offer.discount_value} off`}
                      {campPreview.validated_offer.pricing_rule_id && " (Linked to PricingRule)"}
                    </div>
                  )}
                </div>
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-2">
                    <span className="px-2.5 py-1 rounded-full bg-muted font-semibold">
                      Matched: {campPreview.audience_matched}
                    </span>
                    <span className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-semibold">
                      Eligible Opted-In: {campPreview.eligible_opted_in}
                    </span>
                    <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-semibold">
                      Opt-Out Excluded: {campPreview.excluded_opt_out}
                    </span>
                  </div>
                  <div className="border border-border rounded-xl divide-y divide-border overflow-hidden">
                    {campPreview.sample_recipients.length === 0 ? (
                      <p className="p-3 text-muted-foreground">No eligible opted-in sample recipients.</p>
                    ) : (
                      campPreview.sample_recipients.map((r) => (
                        <div key={r.customer_id} className="p-2 flex items-center justify-between">
                          <div>
                            <span className="font-semibold text-foreground">{r.full_name}</span>
                            <span className="ml-2 text-muted-foreground">{r.masked_phone}</span>
                          </div>
                          <span className="font-semibold">₹{r.total_spend}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {campAnalytics && (
            <div className="p-5 rounded-2xl border border-border bg-card space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <BarChart3 className="w-4 h-4 text-primary" />
                  <h4 className="font-semibold text-sm text-foreground">
                    Campaign Delivery & Conversion Tracking
                  </h4>
                </div>
                <button
                  type="button"
                  onClick={() => setCampAnalytics(null)}
                  className="p-1 rounded-lg hover:bg-muted text-muted-foreground"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
                <div className="p-3 rounded-xl border border-border bg-background">
                  <p className="text-[11px] text-muted-foreground">Sent</p>
                  <p className="text-base font-bold text-foreground">{campAnalytics.sent}</p>
                </div>
                <div className="p-3 rounded-xl border border-border bg-background">
                  <p className="text-[11px] text-muted-foreground">Delivered</p>
                  <p className="text-base font-bold text-emerald-700">
                    {campAnalytics.delivered} ({campAnalytics.delivery_rate_pct}%)
                  </p>
                </div>
                <div className="p-3 rounded-xl border border-border bg-background">
                  <p className="text-[11px] text-muted-foreground">Read</p>
                  <p className="text-base font-bold text-primary">
                    {campAnalytics.read} ({campAnalytics.read_rate_pct}%)
                  </p>
                </div>
                <div className="p-3 rounded-xl border border-border bg-background">
                  <p className="text-[11px] text-muted-foreground">Failed</p>
                  <p className="text-base font-bold text-red-700">{campAnalytics.failed}</p>
                </div>
                <div className="p-3 rounded-xl border border-border bg-background">
                  <p className="text-[11px] text-muted-foreground">Opt-Out Skipped</p>
                  <p className="text-base font-bold text-foreground">{campAnalytics.skipped_opt_out}</p>
                </div>
                <div className="p-3 rounded-xl border border-border bg-background">
                  <p className="text-[11px] text-muted-foreground">Freq-Capped</p>
                  <p className="text-base font-bold text-foreground">{campAnalytics.skipped_freq_cap}</p>
                </div>
                <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/50">
                  <p className="text-[11px] text-emerald-800">7d Booked After</p>
                  <p className="text-base font-bold text-emerald-900">{campAnalytics.booked_after_count}</p>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      <Dialog
        isOpen={Boolean(rejectModalCampaignId)}
        onClose={() => setRejectModalCampaignId(null)}
        title="Reject Campaign"
        description="Optionally provide a rejection reason or review note."
      >
        <div className="space-y-4">
          <input
            type="text"
            value={rejectNoteInput}
            onChange={(e) => setRejectNoteInput(e.target.value)}
            placeholder="Optional rejection reason/note"
            className="w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setRejectModalCampaignId(null)}
              className="px-3 py-2 rounded-xl border border-border text-xs font-semibold text-foreground"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                const targetId = rejectModalCampaignId;
                const noteVal = rejectNoteInput;
                setRejectModalCampaignId(null);
                if (targetId) {
                  await handleCampaignApproval(targetId, "reject", noteVal);
                }
              }}
              className="px-4 py-2 rounded-xl bg-red-600 text-white text-xs font-semibold"
            >
              Confirm Reject
            </button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
