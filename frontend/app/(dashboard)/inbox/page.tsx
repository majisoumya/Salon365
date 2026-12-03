"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import {
  MessageCircle,
  Send,
  UserCheck,
  Bot,
  Bell,
  AlertTriangle,
  RefreshCw,
  Play,
  RotateCcw,
  BookOpen,
  Plus,
  CheckCircle2,
  AlertCircle,
  Clock,
  Activity,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

interface ConversationItem {
  id: string;
  branch_id: string;
  customer_id?: string | null;
  customer_phone: string;
  status: string;
  unread_count: number;
  last_inbound_at?: string | null;
  window_open_until?: string | null;
  is_within_24h_window: boolean;
  updated_at: string;
}

interface MessageItem {
  id: string;
  direction: "inbound" | "outbound";
  msg_type: string;
  content_text?: string | null;
  template_name?: string | null;
  status: string;
  error_message?: string | null;
  created_at: string;
}

interface NotificationItem {
  id: string;
  notification_type: string;
  channel: string;
  recipient_phone?: string | null;
  template_key?: string | null;
  body_preview?: string | null;
  status: string;
  attempts: number;
  max_attempts: number;
  error_code?: string | null;
  skip_or_error_reason?: string | null;
  scheduled_for: string;
  sent_at?: string | null;
  delivered_at?: string | null;
  read_at?: string | null;
}

interface KnowledgeArticleItem {
  id: string;
  branch_id?: string | null;
  title: string;
  category: string;
  content: string;
  keywords: string[];
  is_active: boolean;
}

export default function WhatsAppInboxPage() {
  const { token, hasPermission } = useAuth();
  const { activeBranch } = useBranch();

  const canRead = hasPermission("conversations.read", activeBranch?.id);
  const canWrite = hasPermission("conversations.write", activeBranch?.id);
  const canEditSettings = hasPermission("settings.manage", activeBranch?.id);

  const [activeTab, setActiveTab] = useState<"chats" | "notifications" | "ai">("chats");
  const [statusMsg, setStatusMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  // Conversations & Thread State
  const [waStatus, setWaStatus] = useState<any>(null);
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [selectedConv, setSelectedConv] = useState<ConversationItem | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [replyText, setReplyText] = useState("");
  const [testAiInput, setTestAiInput] = useState("");

  // Notifications & Escalations State
  const [notifSubView, setNotifSubView] = useState<"all" | "escalations">("all");
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [escalations, setEscalations] = useState<NotificationItem[]>([]);

  // AI Knowledge, Pending Actions & Logs
  const [articles, setArticles] = useState<KnowledgeArticleItem[]>([]);
  const [pendingActions, setPendingActions] = useState<any[]>([]);
  const [aiLogs, setAiLogs] = useState<any[]>([]);
  const [artTitle, setArtTitle] = useState("");
  const [artCat, setArtCat] = useState<"faq" | "aftercare" | "product" | "policy">("faq");
  const [artContent, setArtContent] = useState("");
  const [artKeywords, setArtKeywords] = useState("");

  const extractErr = async (res: Response, fallback: string) => {
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") return body.detail;
      if (body?.detail?.message) return body.detail.message;
    } catch {
      // ignore
    }
    return fallback;
  };

  const loadAll = useCallback(async () => {
    if (!token || !activeBranch?.id || !canRead) return;
    try {
      const [wsRes, convRes, nRes, eRes, kRes, pRes, lRes] = await Promise.all([
        fetch(`${API_BASE_URL}/whatsapp/status`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/branches/${activeBranch.id}/conversations?limit=50`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/notifications?branch_id=${activeBranch.id}&limit=60`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/notifications/escalations?branch_id=${activeBranch.id}&limit=40`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/ai/knowledge?branch_id=${activeBranch.id}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/ai/pending-actions?branch_id=${activeBranch.id}`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch(`${API_BASE_URL}/ai/logs?branch_id=${activeBranch.id}&limit=40`, {
          headers: { Authorization: `Bearer ${token}` },
        }),
      ]);

      if (wsRes.ok) setWaStatus(await wsRes.json());
      if (convRes.ok) {
        const list = await convRes.json();
        setConversations(list);
        if (selectedConv) {
          const updated = list.find((c: ConversationItem) => c.id === selectedConv.id);
          if (updated) setSelectedConv(updated);
        } else if (list.length > 0) {
          setSelectedConv(list[0]);
        }
      }
      if (nRes.ok) setNotifications(await nRes.json());
      if (eRes.ok) setEscalations(await eRes.json());
      if (kRes.ok) setArticles(await kRes.json());
      if (pRes.ok) setPendingActions(await pRes.json());
      if (lRes.ok) setAiLogs(await lRes.json());
    } catch {
      setStatusMsg({ type: "error", text: "Failed to load WhatsApp & AI Desk data." });
    }
  }, [token, activeBranch?.id, canRead, selectedConv]);

  const loadMessages = useCallback(async (convId: string) => {
    if (!token || !convId) return;
    try {
      const res = await fetch(`${API_BASE_URL}/conversations/${convId}/messages?limit=100`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) setMessages(await res.json());
    } catch {
      // ignore
    }
  }, [token]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (selectedConv?.id) loadMessages(selectedConv.id);
  }, [selectedConv?.id, loadMessages]);

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !activeBranch?.id || !selectedConv || !replyText.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/whatsapp/send`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch.id,
          to_phone: selectedConv.customer_phone,
          text: replyText.trim(),
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to send WhatsApp message."));
      setReplyText("");
      await loadMessages(selectedConv.id);
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleTakeoverOrHandback = async (action: "takeover" | "handback") => {
    if (!token || !selectedConv) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/conversations/${selectedConv.id}/${action}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(await extractErr(res, `Failed to ${action} conversation.`));
      const updated = await res.json();
      setSelectedConv(updated);
      setStatusMsg({
        type: "success",
        text: action === "takeover" ? "Human agent took over conversation (AI paused)." : "Handed conversation back to AI receptionist.",
      });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleTestAiTurn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !activeBranch?.id || !selectedConv || !testAiInput.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/receptionist/turn`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch.id,
          from_phone: selectedConv.customer_phone,
          conversation_id: selectedConv.id,
          message_text: testAiInput.trim(),
          send_whatsapp_reply: true,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "AI receptionist turn failed."));
      setTestAiInput("");
      await loadMessages(selectedConv.id);
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleProcessReminders = async () => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/notifications/reminders/process`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to process due reminders."));
      const data = await res.json();
      setStatusMsg({
        type: "success",
        text: `Processed ${data.processed ?? 0} reminders: ${data.sent ?? 0} sent, ${data.failed ?? 0} failed, ${data.skipped ?? 0} skipped.`,
      });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleRetryNotification = async (notifId: string) => {
    if (!token) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/notifications/${notifId}/retry`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(await extractErr(res, "Retry failed."));
      setStatusMsg({ type: "success", text: "Retried notification delivery." });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCreateArticle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !activeBranch?.id || !artTitle.trim() || !artContent.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/ai/knowledge`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch.id,
          title: artTitle.trim(),
          category: artCat,
          content: artContent.trim(),
          keywords: artKeywords
            .split(",")
            .map((k) => k.trim())
            .filter(Boolean),
          is_active: true,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to save knowledge article."));
      setArtTitle("");
      setArtContent("");
      setArtKeywords("");
      setStatusMsg({ type: "success", text: "Added approved knowledge article for AI grounding." });
      await loadAll();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  if (!activeBranch) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        Select an active branch in the top bar to open the WhatsApp & AI Receptionist Desk.
      </div>
    );
  }

  if (!canRead) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        You need <code>conversations.read</code> permission to view WhatsApp conversations & notifications.
      </div>
    );
  }

  const displayedNotifications = notifSubView === "escalations" ? escalations : notifications;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            WhatsApp Inbox, AI Receptionist & Alerts ({activeBranch.name})
          </h1>
          <p className="text-sm text-muted-foreground">
            Live customer conversations, human takeover/handback, reminder delivery queue, staff escalations, and AI knowledge base.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          {waStatus && (
            <span className="px-3 py-1.5 rounded-xl border border-border bg-card font-semibold">
              {waStatus.sandbox_mode ? "Sandbox Mode" : "Meta Cloud Active"} • {waStatus.total_conversations ?? 0} Chats
            </span>
          )}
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
          { key: "chats", label: `Conversations (${conversations.length})`, icon: MessageCircle },
          { key: "notifications", label: `Notifications & Escalations (${escalations.length})`, icon: Bell },
          { key: "ai", label: "AI Knowledge & Tool Audit", icon: BookOpen },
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

      {activeTab === "chats" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <div className="p-4 rounded-2xl border border-border bg-card space-y-2 h-[540px] overflow-y-auto">
            <h3 className="font-semibold text-sm text-foreground mb-2">Branch Threads</h3>
            {conversations.length === 0 ? (
              <p className="text-muted-foreground">No WhatsApp conversations recorded for this branch yet.</p>
            ) : (
              conversations.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelectedConv(c)}
                  className={`w-full text-left p-3 rounded-xl border transition-all space-y-1 ${
                    selectedConv?.id === c.id ? "border-primary bg-primary/5" : "border-border bg-background hover:bg-muted/50"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-foreground">{c.customer_phone}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                        c.status === "human"
                          ? "bg-amber-100 text-amber-900"
                          : c.status === "escalated"
                          ? "bg-red-100 text-red-800"
                          : "bg-emerald-100 text-emerald-800"
                      }`}
                    >
                      {c.status}
                    </span>
                  </div>
                  <p className="text-[11px] text-muted-foreground flex items-center justify-between">
                    <span>{c.is_within_24h_window ? "24h window open" : "Outside 24h (Template req)"}</span>
                    {c.unread_count > 0 && <strong className="text-primary">{c.unread_count} new</strong>}
                  </p>
                </button>
              ))
            )}
          </div>

          <div className="lg:col-span-2 p-5 rounded-2xl border border-border bg-card flex flex-col h-[540px]">
            {!selectedConv ? (
              <div className="flex-1 flex items-center justify-center text-muted-foreground">
                Select a conversation to view messages and manage AI/Human handoff.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-border">
                  <div>
                    <h3 className="font-semibold text-sm text-foreground">{selectedConv.customer_phone}</h3>
                    <p className="text-[11px] text-muted-foreground flex items-center gap-1.5">
                      <Clock className="w-3 h-3" />
                      {selectedConv.is_within_24h_window
                        ? "Free-form reply allowed (within 24h customer care window)"
                        : "Outside 24h window — only approved templates permitted by Meta policy"}
                    </p>
                  </div>
                  {canWrite && (
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={busy || selectedConv.status === "human"}
                        onClick={() => handleTakeoverOrHandback("takeover")}
                        className="px-3 py-1.5 rounded-lg border border-amber-300 bg-amber-50 text-amber-900 font-semibold flex items-center gap-1 disabled:opacity-50"
                      >
                        <UserCheck className="w-3.5 h-3.5" /> Take Over (Human)
                      </button>
                      <button
                        type="button"
                        disabled={busy || selectedConv.status === "bot"}
                        onClick={() => handleTakeoverOrHandback("handback")}
                        className="px-3 py-1.5 rounded-lg border border-emerald-300 bg-emerald-50 text-emerald-900 font-semibold flex items-center gap-1 disabled:opacity-50"
                      >
                        <Bot className="w-3.5 h-3.5" /> Hand Back to AI
                      </button>
                    </div>
                  )}
                </div>

                <div className="flex-1 overflow-y-auto py-3 space-y-2.5">
                  {messages.map((m) => (
                    <div
                      key={m.id}
                      className={`max-w-[80%] p-3 rounded-xl border ${
                        m.direction === "outbound"
                          ? "ml-auto bg-primary/10 border-primary/20 text-foreground"
                          : "mr-auto bg-muted/50 border-border text-foreground"
                      }`}
                    >
                      <p className="whitespace-pre-wrap">{m.content_text || `[Template: ${m.template_name}]`}</p>
                      <p className="text-[10px] text-muted-foreground mt-1 flex items-center justify-between gap-2">
                        <span>{m.direction} • {m.status}</span>
                        <span>{new Date(m.created_at).toLocaleTimeString()}</span>
                      </p>
                    </div>
                  ))}
                </div>

                {canWrite && (
                  <div className="pt-3 border-t border-border space-y-2">
                    <form onSubmit={handleSendReply} className="flex gap-2">
                      <input
                        type="text"
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        placeholder="Send staff reply via WhatsApp..."
                        className="flex-1 px-3 py-2 rounded-lg border border-border bg-background"
                      />
                      <button
                        type="submit"
                        disabled={busy || !replyText.trim()}
                        className="px-4 py-2 rounded-lg bg-primary text-primary-foreground font-semibold flex items-center gap-1.5 disabled:opacity-50"
                      >
                        <Send className="w-3.5 h-3.5" /> Send
                      </button>
                    </form>
                    <form onSubmit={handleTestAiTurn} className="flex gap-2">
                      <input
                        type="text"
                        value={testAiInput}
                        onChange={(e) => setTestAiInput(e.target.value)}
                        placeholder="Simulate inbound customer prompt to AI receptionist..."
                        className="flex-1 px-3 py-1.5 rounded-lg border border-border bg-muted/40"
                      />
                      <button
                        type="submit"
                        disabled={busy || !testAiInput.trim()}
                        className="px-3 py-1.5 rounded-lg border border-border hover:bg-muted font-semibold flex items-center gap-1"
                      >
                        <Bot className="w-3.5 h-3.5" /> Run AI Turn
                      </button>
                    </form>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {activeTab === "notifications" && (
        <div className="p-5 rounded-2xl border border-border bg-card space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setNotifSubView("all")}
                className={`px-3 py-1.5 rounded-lg font-semibold border ${
                  notifSubView === "all" ? "bg-primary text-primary-foreground border-primary" : "border-border"
                }`}
              >
                All Notifications ({notifications.length})
              </button>
              <button
                type="button"
                onClick={() => setNotifSubView("escalations")}
                className={`px-3 py-1.5 rounded-lg font-semibold border flex items-center gap-1.5 ${
                  notifSubView === "escalations" ? "bg-amber-600 text-white border-amber-600" : "border-border text-amber-800"
                }`}
              >
                <AlertTriangle className="w-3.5 h-3.5" /> Staff Escalations ({escalations.length})
              </button>
            </div>
            {canWrite && (
              <button
                type="button"
                disabled={busy}
                onClick={handleProcessReminders}
                className="px-3.5 py-1.5 rounded-lg border border-border hover:bg-muted font-semibold flex items-center gap-1.5"
              >
                <Play className="w-3.5 h-3.5" /> Process Due Reminders
              </button>
            )}
          </div>

          {displayedNotifications.length === 0 ? (
            <p className="text-muted-foreground">No notifications found in this queue.</p>
          ) : (
            <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
              {displayedNotifications.map((n) => (
                <div key={n.id} className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-foreground">
                      <span className="uppercase mr-2 px-1.5 py-0.5 rounded bg-muted text-[10px]">{n.notification_type}</span>
                      {n.recipient_phone || "Staff Channel"} • {n.template_key || n.channel}
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      {n.body_preview || n.skip_or_error_reason || "Queued"} • Scheduled: {new Date(n.scheduled_for).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                        n.status === "read" || n.status === "delivered" || n.status === "sent"
                          ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                          : n.status === "failed"
                          ? "bg-red-50 text-red-800 border border-red-200"
                          : "bg-muted text-foreground"
                      }`}
                    >
                      {n.status} ({n.attempts}/{n.max_attempts})
                    </span>
                    {canWrite && ["failed", "queued", "scheduled"].includes(n.status) && (
                      <button
                        type="button"
                        onClick={() => handleRetryNotification(n.id)}
                        className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted flex items-center gap-1"
                      >
                        <RotateCcw className="w-3 h-3" /> Retry
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeTab === "ai" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          {canEditSettings && (
            <form onSubmit={handleCreateArticle} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
              <h3 className="font-semibold text-sm text-foreground">Add Approved AI Knowledge Article</h3>
              <input
                type="text"
                value={artTitle}
                onChange={(e) => setArtTitle(e.target.value)}
                placeholder="Article Title (e.g. Keratin Aftercare)"
                required
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              />
              <select
                value={artCat}
                onChange={(e) => setArtCat(e.target.value as any)}
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              >
                <option value="faq">FAQ (`faq`)</option>
                <option value="aftercare">Aftercare (`aftercare`)</option>
                <option value="product">Product Info (`product`)</option>
                <option value="policy">Policy (`policy`)</option>
              </select>
              <textarea
                rows={4}
                value={artContent}
                onChange={(e) => setArtContent(e.target.value)}
                placeholder="Approved factual content grounded by AI receptionist..."
                required
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              />
              <input
                type="text"
                value={artKeywords}
                onChange={(e) => setArtKeywords(e.target.value)}
                placeholder="Keywords (comma-separated: wash, keratin, sulfate)"
                className="w-full px-3 py-2 rounded-lg border border-border bg-background"
              />
              <button type="submit" disabled={busy} className="w-full py-2 rounded-xl bg-primary text-primary-foreground font-semibold flex items-center justify-center gap-1.5">
                <Plus className="w-3.5 h-3.5" /> Publish Knowledge Article
              </button>
            </form>
          )}

          <div className={`${canEditSettings ? "lg:col-span-2" : "lg:col-span-3"} space-y-4`}>
            <div className="p-5 rounded-2xl border border-border bg-card space-y-2.5">
              <h3 className="font-semibold text-sm text-foreground">Approved Knowledge Articles ({articles.length})</h3>
              {articles.length === 0 ? (
                <p className="text-muted-foreground">No knowledge articles configured yet.</p>
              ) : (
                articles.map((a) => (
                  <div key={a.id} className="p-3 rounded-xl border border-border space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-foreground">{a.title}</span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-muted uppercase">{a.category}</span>
                    </div>
                    <p className="text-[11px] text-muted-foreground">{a.content}</p>
                  </div>
                ))
              )}
            </div>

            <div className="p-5 rounded-2xl border border-border bg-card space-y-2.5">
              <h3 className="font-semibold text-sm text-foreground flex items-center gap-1.5">
                <Activity className="w-4 h-4 text-primary" /> Pending 2-Step AI Actions ({pendingActions.length}) & Recent Tool Logs ({aiLogs.length})
              </h3>
              {aiLogs.length === 0 ? (
                <p className="text-muted-foreground">No AI tool invocations logged yet.</p>
              ) : (
                <div className="divide-y divide-border border border-border rounded-xl overflow-hidden max-h-60 overflow-y-auto">
                  {aiLogs.map((l: any) => (
                    <div key={l.id} className="p-2.5 flex items-center justify-between">
                      <span>
                        <strong>{l.tool_name}</strong> • {l.validation_status}
                      </span>
                      <span className="text-muted-foreground">{l.latency_ms}ms</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
