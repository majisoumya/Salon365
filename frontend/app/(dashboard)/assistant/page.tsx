"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorPanel } from "@/components/ui/error-panel";
import {
  AlertTriangle,
  Bell,
  Building2,
  CheckCircle2,
  Clock,
  Lightbulb,
  MessageSquare,
  Play,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  XCircle,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

interface PendingActionSummary {
  id: string;
  action_type: string;
  status: string;
  branch_id?: string | null;
  preview_summary: Record<string, any>;
  result_snapshot?: Record<string, any> | null;
  expires_at: string;
  confirmed_at?: string | null;
}

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  actual_data_points?: string[];
  suggestions?: string[];
  data_limitations?: string[];
  tools_used?: string[];
  guardrail_passed?: boolean;
  pending_action?: PendingActionSummary | null;
  ts: string;
}

interface BriefingScheduleItem {
  id: string;
  branch_id?: string | null;
  morning_enabled: boolean;
  morning_time: string;
  evening_enabled: boolean;
  evening_time: string;
  timezone: string;
  delivery_channel: "dashboard" | "whatsapp" | "both";
  recipient_phone?: string | null;
  is_active: boolean;
}

interface BriefingRunItem {
  id: string;
  briefing_type: "morning" | "evening";
  brief_date: string;
  summary_text: string;
  grounded_metrics: Record<string, any>;
  suggestions: string[];
  limitations: string[];
  delivery_channel: string;
  notification_id?: string | null;
  created_at: string;
}

interface AIActionLogItem {
  id: string;
  tool_name: string;
  status: string;
  latency_ms: number;
  llm_model?: string | null;
  arguments: Record<string, any>;
  result_summary?: Record<string, any> | null;
  created_at: string;
}

const QUICK_PROMPTS = [
  "Show revenue definitions, cash collections, refunds, and receivables for the last 30 days",
  "How are today's appointments and operational metrics looking?",
  "Analyze customer retention, opt-ins, and inactive 60+ day clients",
  "Check inventory status and low-stock reorder alerts",
  "Show available booking slots for today",
  "Prepare a 15% win-back offer campaign with code WINBACK15 for inactive clients",
];

export default function AIBusinessAssistantPage() {
  const { token, user, isOwner, hasPermission, hasRole } = useAuth();
  const { branches, activeBranch } = useBranch();

  const canUseAssistant = useMemo(
    () =>
      isOwner ||
      hasPermission("ai.owner_assistant", activeBranch?.id) ||
      (hasRole("branch_manager", activeBranch?.id) && hasPermission("reports.view", activeBranch?.id)),
    [isOwner, hasPermission, hasRole, activeBranch?.id]
  );

  const canViewAllBranches = useMemo(
    () =>
      Boolean(
        isOwner ||
          user?.roles?.some(
            (r) => r.branch_id == null && (r.permissions?.includes("*") || r.permissions?.includes("reports.view"))
          )
      ),
    [isOwner, user]
  );

  const [activeTab, setActiveTab] = useState<"chat" | "briefings" | "logs">("chat");
  const [branchScope, setBranchScope] = useState<string>("active");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [inputText, setInputText] = useState("");
  const [sending, setSending] = useState(false);
  const [confirmBusyId, setConfirmBusyId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Briefings state
  const [schedules, setSchedules] = useState<BriefingScheduleItem[]>([]);
  const [briefings, setBriefings] = useState<BriefingRunItem[]>([]);
  const [morningEnabled, setMorningEnabled] = useState(true);
  const [morningTime, setMorningTime] = useState("08:30");
  const [eveningEnabled, setEveningEnabled] = useState(true);
  const [eveningTime, setEveningTime] = useState("20:30");
  const [deliveryChannel, setDeliveryChannel] = useState<"dashboard" | "whatsapp" | "both">("dashboard");
  const [recipientPhone, setRecipientPhone] = useState("");
  const [schedBusy, setSchedBusy] = useState(false);
  const [schedNotice, setSchedNotice] = useState<string | null>(null);

  // Audit logs state
  const [logs, setLogs] = useState<AIActionLogItem[]>([]);
  const [logsBusy, setLogsBusy] = useState(false);

  const effectiveBranchId = useMemo(() => {
    if (branchScope === "all") return null;
    if (branchScope === "active") return activeBranch?.id || null;
    return branchScope || null;
  }, [branchScope, activeBranch?.id]);

  const buildHeaders = useCallback((): Record<string, string> => {
    const h: Record<string, string> = { "Content-Type": "application/json" };
    if (token) h.Authorization = `Bearer ${token}`;
    if (effectiveBranchId) h["X-Branch-ID"] = effectiveBranchId;
    return h;
  }, [token, effectiveBranchId]);

  const loadBriefingsAndSchedules = useCallback(async () => {
    if (!token || !canUseAssistant) return;
    try {
      const headers = buildHeaders();
      const [sRes, bRes] = await Promise.all([
        fetch(`${API_BASE_URL}/ai/assistant/briefing-schedule`, { headers }),
        fetch(`${API_BASE_URL}/ai/assistant/briefings?limit=15`, { headers }),
      ]);
      if (sRes.ok) {
        const sData: BriefingScheduleItem[] = await sRes.json();
        setSchedules(sData);
        if (sData.length > 0) {
          const s = sData[0];
          setMorningEnabled(s.morning_enabled);
          setMorningTime(s.morning_time);
          setEveningEnabled(s.evening_enabled);
          setEveningTime(s.evening_time);
          setDeliveryChannel(s.delivery_channel);
          setRecipientPhone(s.recipient_phone || "");
        }
      }
      if (bRes.ok) {
        setBriefings(await bRes.json());
      }
    } catch {
      // Handled gracefully
    }
  }, [token, canUseAssistant, buildHeaders]);

  const loadLogs = useCallback(async () => {
    if (!token || !canUseAssistant) return;
    setLogsBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/logs?actor_kind=owner_assistant&limit=40`, {
        headers: buildHeaders(),
      });
      if (res.ok) {
        setLogs(await res.json());
      }
    } finally {
      setLogsBusy(false);
    }
  }, [token, canUseAssistant, buildHeaders]);

  useEffect(() => {
    if (activeTab === "briefings") loadBriefingsAndSchedules();
    if (activeTab === "logs") loadLogs();
  }, [activeTab, loadBriefingsAndSchedules, loadLogs]);

  const sendMessage = async (msgText?: string) => {
    const clean = (msgText ?? inputText).trim();
    if (!clean || !token || sending) return;

    setErrorMsg(null);
    setSending(true);
    if (!msgText) setInputText("");

    setTurns((prev) => [
      ...prev,
      { role: "user", content: clean, ts: new Date().toISOString() },
    ]);

    try {
      const res = await fetch(`${API_BASE_URL}/ai/assistant/chat`, {
        method: "POST",
        headers: buildHeaders(),
        body: JSON.stringify({
          session_id: sessionId,
          branch_id: effectiveBranchId,
          message: clean,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error?.message || body?.detail || `Assistant request failed (${res.status}).`);
      }
      const data = await res.json();
      setSessionId(data.session_id);
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.reply_text,
          actual_data_points: data.actual_data_points,
          suggestions: data.suggestions,
          data_limitations: data.data_limitations,
          tools_used: data.tools_used,
          guardrail_passed: data.guardrail_passed,
          pending_action: data.pending_action,
          ts: new Date().toISOString(),
        },
      ]);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to contact AI Business Assistant.");
    } finally {
      setSending(false);
    }
  };

  const handleConfirmPending = async (confirmationId: string, decision: "confirm" | "cancel") => {
    if (!token) return;
    setConfirmBusyId(confirmationId);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/assistant/actions/${confirmationId}/${decision}`, {
        method: "POST",
        headers: buildHeaders(),
        body: decision === "confirm" ? JSON.stringify({ submit_for_approval: true }) : undefined,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error?.message || `Action ${decision} failed.`);
      }
      const updated: PendingActionSummary = await res.json();
      setTurns((prev) =>
        prev.map((t) =>
          t.pending_action?.id === confirmationId ? { ...t, pending_action: updated } : t
        )
      );
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not process pending confirmation.");
    } finally {
      setConfirmBusyId(null);
    }
  };

  const saveBriefingSchedule = async () => {
    if (!token) return;
    setSchedBusy(true);
    setSchedNotice(null);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/assistant/briefing-schedule`, {
        method: "PUT",
        headers: buildHeaders(),
        body: JSON.stringify({
          branch_id: effectiveBranchId,
          morning_enabled: morningEnabled,
          morning_time: morningTime,
          evening_enabled: eveningEnabled,
          evening_time: eveningTime,
          delivery_channel: deliveryChannel,
          recipient_phone: recipientPhone.trim() || null,
          is_active: true,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error?.message || "Failed to save briefing schedule.");
      }
      setSchedNotice("Morning & Evening executive briefing schedule saved.");
      await loadBriefingsAndSchedules();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update briefing schedule.");
    } finally {
      setSchedBusy(false);
    }
  };

  const triggerBriefing = async (kind: "morning" | "evening") => {
    if (!token) return;
    setSchedBusy(true);
    setSchedNotice(null);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/assistant/briefings/generate`, {
        method: "POST",
        headers: buildHeaders(),
        body: JSON.stringify({ briefing_type: kind, branch_id: effectiveBranchId }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error?.message || `Failed to generate ${kind} briefing.`);
      }
      setSchedNotice(`Generated grounded ${kind} executive briefing.`);
      await loadBriefingsAndSchedules();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to generate briefing.");
    } finally {
      setSchedBusy(false);
    }
  };

  const runDueBriefings = async () => {
    if (!token) return;
    setSchedBusy(true);
    setSchedNotice(null);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/assistant/briefings/process-due`, {
        method: "POST",
        headers: buildHeaders(),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error?.message || "Failed to process due briefings.");
      }
      const stats = await res.json();
      setSchedNotice(
        `Processed ${stats.evaluated_schedules} schedule(s): ${stats.briefings_generated} generated, ${stats.skipped_already_sent} already sent today, ${stats.skipped_not_due} not due yet.`
      );
      await loadBriefingsAndSchedules();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to process due schedules.");
    } finally {
      setSchedBusy(false);
    }
  };

  if (!canUseAssistant) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="AI Business Assistant"
          description="Grounded executive intelligence strictly for organization owners and authorized branch managers."
        />
        <ErrorPanel
          title="Owner or Manager Access Required"
          message="Your account does not hold 'ai.owner_assistant' or branch-manager reporting privileges."
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Business Assistant"
        description="Tool-grounded executive queries separating actual database metrics, advisory suggestions, and explicit data limitations — with two-step validated campaign creation."
        badge={
          <Badge variant="success" hasDot>
            Grounded Tools Only
          </Badge>
        }
        actions={
          <div className="flex items-center gap-2">
            <Building2 className="w-4 h-4 text-muted-foreground" />
            <select
              value={branchScope}
              onChange={(e) => {
                setBranchScope(e.target.value);
                setSessionId(null);
              }}
              className="px-3 py-1.5 rounded-lg border border-border bg-card text-xs font-medium"
            >
              <option value="active">
                Active Branch ({activeBranch ? `${activeBranch.name} - ${activeBranch.code}` : "Default"})
              </option>
              {canViewAllBranches && <option value="all">All Authorized Branches</option>}
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>
          </div>
        }
      />

      {errorMsg && <ErrorPanel title="Assistant Error" message={errorMsg} />}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-3">
        {[
          { key: "chat", label: "Executive Chat & Offer Drafts", icon: Sparkles },
          { key: "briefings", label: "Morning & Evening Briefings", icon: Bell },
          { key: "logs", label: "AI Tool Audit Trail", icon: Terminal },
        ].map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => setActiveTab(key as "chat" | "briefings" | "logs")}
            className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all ${
              activeTab === key
                ? "bg-primary text-primary-foreground shadow-sm"
                : "bg-card border border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: CONVERSATIONAL ASSISTANT */}
      {activeTab === "chat" && (
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          <Card className="lg:col-span-1 h-fit">
            <CardHeader>
              <CardTitle className="text-sm">Quick Executive Queries</CardTitle>
              <CardDescription className="text-xs">
                Every response calls live backend tools; zero fabricated figures.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  disabled={sending}
                  onClick={() => sendMessage(q)}
                  className="w-full text-left p-2.5 rounded-xl border border-border bg-muted/30 hover:bg-muted text-xs leading-relaxed transition-colors disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            </CardContent>
          </Card>

          <Card className="lg:col-span-3 flex flex-col min-h-[540px]">
            <CardHeader className="border-b border-border/60">
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-sm flex items-center gap-2">
                    <MessageSquare className="w-4 h-4 text-primary" />
                    Grounded Business Intelligence Chat
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Fact vs Suggestion separation • Validated two-step campaign confirmation
                  </CardDescription>
                </div>
                {sessionId && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setSessionId(null);
                      setTurns([]);
                    }}
                  >
                    New Session
                  </Button>
                )}
              </div>
            </CardHeader>

            <CardContent className="flex-1 overflow-y-auto space-y-4 py-4 max-h-[520px]">
              {turns.length === 0 ? (
                <EmptyState
                  icon={<Sparkles className="w-7 h-7 text-primary" />}
                  title="Ask about revenue, collections, clients, stock, slots, or offers"
                  description="Select a quick prompt on the left or type any business question below. Actual DB data, advisory suggestions, and data limitations are always labeled separately."
                />
              ) : (
                turns.map((turn, idx) => (
                  <div
                    key={idx}
                    className={`flex ${turn.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    {turn.role === "user" ? (
                      <div className="max-w-[82%] rounded-2xl px-4 py-2.5 bg-primary text-primary-foreground text-xs leading-relaxed">
                        {turn.content}
                      </div>
                    ) : (
                      <div className="w-full max-w-[94%] rounded-2xl border border-border bg-muted/25 p-4 space-y-3 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-border/50">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {(turn.tools_used || []).map((t, i) => (
                              <Badge key={`${t}-${i}`} variant="muted">
                                tool: {t}
                              </Badge>
                            ))}
                          </div>
                          <Badge variant={turn.guardrail_passed ? "success" : "warning"}>
                            {turn.guardrail_passed ? "Grounding Verified" : "Guardrail Filtered"}
                          </Badge>
                        </div>

                        {turn.actual_data_points && turn.actual_data_points.length > 0 && (
                          <div className="space-y-1">
                            <p className="font-bold text-emerald-700 dark:text-emerald-400 flex items-center gap-1.5">
                              <CheckCircle2 className="w-3.5 h-3.5" /> Actual Database Data
                            </p>
                            <ul className="list-disc pl-5 space-y-1 text-foreground">
                              {turn.actual_data_points.map((pt, i) => (
                                <li key={i}>{pt}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {turn.suggestions && turn.suggestions.length > 0 && (
                          <div className="space-y-1 pt-1">
                            <p className="font-bold text-amber-700 dark:text-amber-400 flex items-center gap-1.5">
                              <Lightbulb className="w-3.5 h-3.5" /> Advisory Suggestions (Non-Factual)
                            </p>
                            <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
                              {turn.suggestions.map((sg, i) => (
                                <li key={i}>{sg}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {turn.data_limitations && turn.data_limitations.length > 0 && (
                          <div className="space-y-1 pt-1">
                            <p className="font-bold text-slate-600 dark:text-slate-400 flex items-center gap-1.5">
                              <ShieldAlert className="w-3.5 h-3.5" /> Data Limitations &amp; Scope
                            </p>
                            <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
                              {turn.data_limitations.map((lim, i) => (
                                <li key={i}>{lim}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {turn.pending_action && (
                          <div className="p-3.5 rounded-xl border border-primary/40 bg-card space-y-2">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-bold text-foreground">
                                Campaign / Offer Confirmation Required
                              </span>
                              <Badge
                                variant={
                                  turn.pending_action.status === "confirmed"
                                    ? "success"
                                    : turn.pending_action.status === "pending"
                                    ? "warning"
                                    : "muted"
                                }
                              >
                                {turn.pending_action.status}
                              </Badge>
                            </div>
                            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-[11px] text-muted-foreground">
                              <div>
                                Offer:{" "}
                                <strong className="text-foreground">
                                  {turn.pending_action.preview_summary?.discount_label}
                                </strong>
                              </div>
                              <div>
                                Code:{" "}
                                <strong className="font-mono text-foreground">
                                  {turn.pending_action.preview_summary?.promo_code}
                                </strong>
                              </div>
                              <div>
                                Opted-in Reach:{" "}
                                <strong className="text-foreground">
                                  {turn.pending_action.preview_summary?.eligible_opted_in_count} clients
                                </strong>
                              </div>
                            </div>
                            {turn.pending_action.status === "pending" && (
                              <div className="flex items-center gap-2 pt-1">
                                <Button
                                  size="sm"
                                  variant="primary"
                                  disabled={confirmBusyId === turn.pending_action.id}
                                  onClick={() =>
                                    handleConfirmPending(turn.pending_action!.id, "confirm")
                                  }
                                  leftIcon={<CheckCircle2 className="w-3.5 h-3.5" />}
                                >
                                  Confirm &amp; Create Campaign
                                </Button>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={confirmBusyId === turn.pending_action.id}
                                  onClick={() =>
                                    handleConfirmPending(turn.pending_action!.id, "cancel")
                                  }
                                  leftIcon={<XCircle className="w-3.5 h-3.5" />}
                                >
                                  Cancel Draft
                                </Button>
                              </div>
                            )}
                            {turn.pending_action.status === "confirmed" &&
                              turn.pending_action.result_snapshot && (
                                <p className="text-[11px] text-emerald-700 font-semibold">
                                  Campaign created ({turn.pending_action.result_snapshot.status}) — Promo
                                  Code: {turn.pending_action.result_snapshot.promo_code}
                                </p>
                              )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))
              )}
            </CardContent>

            <div className="p-4 border-t border-border/60 flex items-center gap-2">
              <input
                type="text"
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    sendMessage();
                  }
                }}
                placeholder="Ask about revenue, collections, appointments, inventory, slots, or draft a validated offer..."
                className="flex-1 px-3.5 py-2 rounded-xl border border-border bg-background text-xs"
              />
              <Button
                variant="primary"
                size="sm"
                onClick={() => sendMessage()}
                disabled={sending || !inputText.trim()}
                leftIcon={<Send className="w-3.5 h-3.5" />}
              >
                {sending ? "Thinking..." : "Ask AI"}
              </Button>
            </div>
          </Card>
        </div>
      )}

      {/* TAB 2: MORNING & EVENING SCHEDULED BRIEFINGS */}
      {activeTab === "briefings" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm flex items-center gap-2">
                <Clock className="w-4 h-4 text-primary" />
                Scheduled Summary Preferences
              </CardTitle>
              <CardDescription className="text-xs">
                Idempotent timezone-aware Morning &amp; Evening executive briefs delivered to Dashboard
                or WhatsApp.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              {schedNotice && (
                <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 font-medium">
                  {schedNotice}
                </div>
              )}

              <div className="flex items-center justify-between gap-2">
                <label className="font-semibold flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={morningEnabled}
                    onChange={(e) => setMorningEnabled(e.target.checked)}
                  />
                  Morning Brief
                </label>
                <input
                  type="time"
                  value={morningTime}
                  onChange={(e) => setMorningTime(e.target.value)}
                  className="px-2.5 py-1 rounded-lg border border-border bg-background"
                />
              </div>

              <div className="flex items-center justify-between gap-2">
                <label className="font-semibold flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={eveningEnabled}
                    onChange={(e) => setEveningEnabled(e.target.checked)}
                  />
                  Evening Close Brief
                </label>
                <input
                  type="time"
                  value={eveningTime}
                  onChange={(e) => setEveningTime(e.target.value)}
                  className="px-2.5 py-1 rounded-lg border border-border bg-background"
                />
              </div>

              <div className="space-y-1">
                <label className="font-semibold">Delivery Channel</label>
                <select
                  value={deliveryChannel}
                  onChange={(e) =>
                    setDeliveryChannel(e.target.value as "dashboard" | "whatsapp" | "both")
                  }
                  className="w-full px-3 py-2 rounded-lg border border-border bg-background"
                >
                  <option value="dashboard">Dashboard Feed Only</option>
                  <option value="whatsapp">WhatsApp Staff Channel</option>
                  <option value="both">Both Dashboard &amp; WhatsApp</option>
                </select>
              </div>

              {(deliveryChannel === "whatsapp" || deliveryChannel === "both") && (
                <div className="space-y-1">
                  <label className="font-semibold">Recipient WhatsApp Phone (E.164)</label>
                  <input
                    type="text"
                    value={recipientPhone}
                    onChange={(e) => setRecipientPhone(e.target.value)}
                    placeholder="+919820011223"
                    className="w-full px-3 py-2 rounded-lg border border-border bg-background font-mono"
                  />
                </div>
              )}

              <Button
                variant="primary"
                size="sm"
                className="w-full"
                disabled={schedBusy}
                onClick={saveBriefingSchedule}
              >
                Save Briefing Schedule
              </Button>

              <div className="pt-3 border-t border-border/60 space-y-2">
                <div className="grid grid-cols-2 gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={schedBusy}
                    onClick={() => triggerBriefing("morning")}
                  >
                    Morning Brief Now
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={schedBusy}
                    onClick={() => triggerBriefing("evening")}
                  >
                    Evening Brief Now
                  </Button>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  className="w-full"
                  disabled={schedBusy}
                  onClick={runDueBriefings}
                  leftIcon={<Play className="w-3.5 h-3.5" />}
                >
                  Run Due Schedules ({schedules.length})
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-sm">Generated Executive Briefings</CardTitle>
              <CardDescription className="text-xs">
                Deduplicated per briefing type and local calendar date.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {briefings.length === 0 ? (
                <EmptyState
                  title="No briefings generated yet"
                  description="Click Morning Brief Now or Evening Brief Now to generate a grounded summary."
                />
              ) : (
                briefings.map((b) => (
                  <div
                    key={b.id}
                    className="p-4 rounded-xl border border-border bg-muted/20 space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge variant={b.briefing_type === "morning" ? "primary" : "success"}>
                          {b.briefing_type.toUpperCase()}
                        </Badge>
                        <span className="font-mono font-semibold">{b.brief_date}</span>
                        <span className="text-muted-foreground">({b.delivery_channel})</span>
                      </div>
                      <span className="text-[11px] text-muted-foreground">
                        {new Date(b.created_at).toLocaleString()}
                      </span>
                    </div>
                    <pre className="whitespace-pre-wrap font-sans text-foreground leading-relaxed">
                      {b.summary_text}
                    </pre>
                    {b.limitations.length > 0 && (
                      <p className="text-[11px] text-muted-foreground">
                        Limitations: {b.limitations.join(" • ")}
                      </p>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* TAB 3: AUDIT LOGS */}
      {activeTab === "logs" && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-sm flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-primary" />
                  Owner Assistant Tool Action Logs
                </CardTitle>
                <CardDescription className="text-xs">
                  PII-redacted audit records of every tool execution, validation rejection, and error.
                </CardDescription>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={loadLogs}
                disabled={logsBusy}
                leftIcon={<RefreshCw className={`w-3.5 h-3.5 ${logsBusy ? "animate-spin" : ""}`} />}
              >
                Refresh
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {logs.length === 0 ? (
              <EmptyState
                title="No owner assistant logs yet"
                description="Tool calls appear here once you query the assistant or run briefings."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2 font-semibold">Timestamp</th>
                      <th className="py-2 font-semibold">Tool</th>
                      <th className="py-2 font-semibold">Status</th>
                      <th className="py-2 font-semibold">Model</th>
                      <th className="py-2 font-semibold text-right">Latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((lg) => (
                      <tr key={lg.id} className="border-b border-border/50">
                        <td className="py-2 font-mono text-[11px]">
                          {new Date(lg.created_at).toLocaleString()}
                        </td>
                        <td className="py-2 font-semibold font-mono">{lg.tool_name}</td>
                        <td className="py-2">
                          <Badge
                            variant={
                              lg.status === "ok"
                                ? "success"
                                : lg.status === "rejected"
                                ? "warning"
                                : "destructive"
                            }
                          >
                            {lg.status}
                          </Badge>
                        </td>
                        <td className="py-2 text-muted-foreground">{lg.llm_model || "-"}</td>
                        <td className="py-2 text-right font-mono">{lg.latency_ms} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
