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
  Eye,
  Lock,
  Megaphone,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Users,
} from "lucide-react";

interface CampaignItem {
  id: string;
  name: string;
  status: string;
  channel: string;
  template_key: string;
  segment_id?: string | null;
  scheduled_at?: string | null;
  sent_count?: number;
  created_at: string;
}

interface SegmentItem {
  id: string;
  name: string;
  description?: string | null;
  is_system: boolean;
}

interface RetentionRuleItem {
  id: string;
  rule_type: string;
  name: string;
  is_enabled: boolean;
  template_key: string;
  cooldown_days: number;
}

export default function BranchMarketingPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canManage = hasPermission("marketing.manage", branchId);

  const [tab, setTab] = useState<"campaigns" | "segments" | "retention">("campaigns");
  const [campaigns, setCampaigns] = useState<CampaignItem[]>([]);
  const [segments, setSegments] = useState<SegmentItem[]>([]);
  const [rules, setRules] = useState<RetentionRuleItem[]>([]);
  const [previewInfo, setPreviewInfo] = useState<{
    name: string;
    total_matched: number;
    eligible_opted_in_count: number;
    excluded_opt_out_count: number;
  } | null>(null);

  const [showAdd, setShowAdd] = useState(false);
  const [campName, setCampName] = useState("");
  const [segmentId, setSegmentId] = useState("");
  const [templateKey, setTemplateKey] = useState("seasonal_offer");
  const [scheduledAt, setScheduledAt] = useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    if (!branchId || !canManage) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const [cRes, sRes, rRes] = await Promise.all([
        apiFetch(`/marketing/campaigns?branch_id=${branchId}`),
        apiFetch("/marketing/segments"),
        apiFetch("/marketing/retention-rules"),
      ]);
      if (cRes.ok) setCampaigns(await cRes.json());
      if (sRes.ok) {
        const segs: SegmentItem[] = await sRes.json();
        setSegments(segs);
        if (segs.length > 0 && !segmentId) setSegmentId(segs[0].id);
      }
      if (rRes.ok) setRules(await rRes.json());
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canManage, segmentId, apiFetch]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!canManage) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>marketing.manage</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleCreateCampaign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!branchId || !campName.trim()) return;
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch("/marketing/campaigns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: campName.trim(),
          branch_id: branchId,
          segment_id: segmentId || undefined,
          channel: "whatsapp",
          template_key: templateKey,
          scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : undefined,
        }),
      });
      if (res.ok) {
        setCampName("");
        setScheduledAt("");
        setShowAdd(false);
        await loadData();
        setMsg({ type: "success", text: "Branch campaign created as draft." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to create campaign." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handlePreview = async (c: CampaignItem) => {
    const res = await apiFetch(`/marketing/campaigns/${c.id}/preview`, { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      setPreviewInfo({ name: c.name, ...data });
    }
  };

  const handleSubmitForApproval = async (c: CampaignItem) => {
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/marketing/campaigns/${c.id}/submit`, { method: "POST" });
      if (res.ok) {
        await loadData();
        setMsg({ type: "success", text: `Campaign "${c.name}" submitted for approval.` });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Submission failed." });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleToggleStatus = async (c: CampaignItem, nextStatus: "paused" | "scheduled") => {
    setIsSaving(true);
    setMsg(null);
    try {
      const res = await apiFetch(`/marketing/campaigns/${c.id}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (res.ok) {
        await loadData();
        setMsg({ type: "success", text: `Campaign "${c.name}" marked ${nextStatus}.` });
      }
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Branch Marketing & Retention"
        description="Manage branch campaigns, consent-aware customer segments, and automated retention rules."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <>
            <PortalButton variant="outline" onClick={loadData} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
            <PortalButton onClick={() => setShowAdd((p) => !p)}>
              <Plus className="w-3.5 h-3.5" />
              New Campaign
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
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[1, 2, 3].map((n) => (
            <PortalSkeletonCard key={n} />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <PortalStatCard
            title="Campaigns"
            value={campaigns.length}
            period="Branch & org campaigns"
            icon={<Megaphone className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Audience Segments"
            value={segments.length}
            period="Consent-filtered groups"
            icon={<Users className="w-4 h-4" />}
          />
          <PortalStatCard
            title="Active Retention Rules"
            value={rules.filter((r) => r.is_enabled).length}
            period={`${rules.length} configured`}
            icon={<Sparkles className="w-4 h-4" />}
          />
        </div>
      )}

      {showAdd && (
        <PortalCard className="p-5">
          <form onSubmit={handleCreateCampaign} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Campaign Name</label>
              <PortalInput required value={campName} onChange={(e) => setCampName(e.target.value)} placeholder="Festive Hair Spa" />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Target Segment</label>
              <select
                value={segmentId}
                onChange={(e) => setSegmentId(e.target.value)}
                className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-xs text-foreground"
              >
                {segments.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-foreground">Template Key</label>
              <PortalInput value={templateKey} onChange={(e) => setTemplateKey(e.target.value)} />
            </div>
            <PortalButton type="submit" disabled={isSaving}>
              Create Draft
            </PortalButton>
          </form>
        </PortalCard>
      )}

      {previewInfo && (
        <PortalCard className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-primary/30 bg-primary/5">
          <div className="text-xs">
            <p className="font-bold text-foreground">Audience Preview: {previewInfo.name}</p>
            <p className="text-muted-foreground">
              Matched: {previewInfo.total_matched} · Opted-In Eligible: {previewInfo.eligible_opted_in_count} ·
              Excluded Opt-Out: {previewInfo.excluded_opt_out_count}
            </p>
          </div>
          <PortalButton variant="outline" onClick={() => setPreviewInfo(null)}>
            Dismiss
          </PortalButton>
        </PortalCard>
      )}

      <div className="inline-flex rounded-xl border border-border p-1 bg-muted/40">
        {[
          { id: "campaigns", label: "Campaigns" },
          { id: "segments", label: "Segments" },
          { id: "retention", label: "Retention Rules" },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as any)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
              tab === t.id ? "bg-card text-foreground shadow-sm" : "text-muted-foreground"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "campaigns" && (
        <PortalCard className="p-5 space-y-2.5">
          {campaigns.length === 0 ? (
            <p className="text-xs text-muted-foreground py-8 text-center">
              No marketing campaigns configured for this branch yet.
            </p>
          ) : (
            campaigns.map((c) => (
              <div
                key={c.id}
                className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-muted/40 text-xs"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-foreground">{c.name}</span>
                    <PortalBadge variant={c.status === "completed" ? "success" : "primary"}>
                      {c.status.replace("_", " ")}
                    </PortalBadge>
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Channel: {c.channel} · Template: {c.template_key} · Sent: {c.sent_count ?? 0}
                  </p>
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                  <PortalButton variant="outline" onClick={() => handlePreview(c)}>
                    <Eye className="w-3.5 h-3.5" />
                    Preview Audience
                  </PortalButton>
                  {c.status === "draft" && (
                    <PortalButton disabled={isSaving} onClick={() => handleSubmitForApproval(c)}>
                      <Send className="w-3.5 h-3.5" />
                      Submit
                    </PortalButton>
                  )}
                  {c.status === "scheduled" && (
                    <PortalButton variant="outline" disabled={isSaving} onClick={() => handleToggleStatus(c, "paused")}>
                      <Pause className="w-3.5 h-3.5" />
                      Pause
                    </PortalButton>
                  )}
                  {c.status === "paused" && (
                    <PortalButton variant="outline" disabled={isSaving} onClick={() => handleToggleStatus(c, "scheduled")}>
                      <Play className="w-3.5 h-3.5" />
                      Resume
                    </PortalButton>
                  )}
                </div>
              </div>
            ))
          )}
        </PortalCard>
      )}

      {tab === "segments" && (
        <PortalCard className="p-5 space-y-2.5">
          {segments.map((s) => (
            <div key={s.id} className="p-3.5 rounded-xl border border-border bg-muted/40 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-foreground">{s.name}</span>
                <PortalBadge variant="neutral">{s.is_system ? "System" : "Custom"}</PortalBadge>
              </div>
              {s.description && <p className="text-[11px] text-muted-foreground mt-0.5">{s.description}</p>}
            </div>
          ))}
        </PortalCard>
      )}

      {tab === "retention" && (
        <PortalCard className="p-5 space-y-2.5">
          {rules.map((r) => (
            <div key={r.id} className="flex items-center justify-between p-3.5 rounded-xl border border-border bg-muted/40 text-xs">
              <div>
                <p className="font-bold text-foreground">{r.name}</p>
                <p className="text-[11px] text-muted-foreground">
                  Type: {r.rule_type} · Template: {r.template_key} · Cooldown: {r.cooldown_days}d
                </p>
              </div>
              <PortalBadge variant={r.is_enabled ? "success" : "warning"}>
                {r.is_enabled ? "Enabled" : "Paused"}
              </PortalBadge>
            </div>
          ))}
        </PortalCard>
      )}
    </div>
  );
}
