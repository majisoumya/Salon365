"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
  PortalPageHeader,
  usePortalAuth,
} from "@salon360/portal-shared";
import { Lock, MessageCircle, RefreshCw, Search, Send } from "lucide-react";

interface ConversationItem {
  id: string;
  branch_id: string;
  customer_id?: string | null;
  customer_phone: string;
  status: string;
  unread_count: number;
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
  created_at: string;
}

export default function BranchInboxPage() {
  const { activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("conversations.read", branchId);
  const canReply = hasPermission("conversations.reply", branchId);

  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [selected, setSelected] = useState<ConversationItem | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [replyText, setReplyText] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadConversations = useCallback(async () => {
    if (!branchId || !canRead) {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const res = await apiFetch(`/branches/${branchId}/conversations`);
      if (res.ok) {
        const list: ConversationItem[] = await res.json();
        setConversations(list);
        if (list.length > 0 && !selected) {
          setSelected(list[0]);
        }
      }
    } finally {
      setIsLoading(false);
    }
  }, [branchId, canRead, apiFetch]);

  const loadMessages = useCallback(
    async (convId: string) => {
      const res = await apiFetch(`/conversations/${convId}/messages`);
      if (res.ok) {
        setMessages(await res.json());
      }
    },
    [apiFetch]
  );

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    if (selected?.id) {
      loadMessages(selected.id);
    }
  }, [selected?.id, loadMessages]);

  const filtered = useMemo(() => {
    return conversations.filter((c) => {
      if (statusFilter !== "all" && c.status !== statusFilter) return false;
      if (search.trim() && !c.customer_phone.toLowerCase().includes(search.toLowerCase())) {
        return false;
      }
      return true;
    });
  }, [conversations, statusFilter, search]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">
          Missing <code>conversations.read</code> permission for {activeBranch?.name || "this branch"}.
        </p>
      </PortalCard>
    );
  }

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canReply || !selected || !replyText.trim() || !branchId) return;
    setIsSending(true);
    setMsg(null);
    try {
      const res = await apiFetch("/whatsapp/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: branchId,
          customer_phone: selected.customer_phone,
          conversation_id: selected.id,
          msg_type: "text",
          content_text: replyText.trim(),
        }),
      });
      if (res.ok) {
        setReplyText("");
        await loadMessages(selected.id);
        setMsg({ type: "success", text: "Message dispatched via WhatsApp integration." });
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg({ type: "error", text: err?.error?.message || err?.detail || "Failed to send message." });
      }
    } finally {
      setIsSending(false);
    }
  };

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="WhatsApp & AI Inbox"
        description="Monitor AI receptionist conversations, customer escalations, and branch staff replies."
        badge={<PortalBadge variant="primary">{activeBranch?.name}</PortalBadge>}
        actions={
          <PortalButton variant="outline" onClick={loadConversations} disabled={isLoading}>
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Refresh
          </PortalButton>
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

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <PortalCard className="p-4 space-y-3">
          <div className="flex gap-2">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
              <PortalInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search phone..."
                className="pl-8 py-2 text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-xl border border-input bg-background px-2.5 py-2 text-xs text-foreground"
            >
              <option value="all">All</option>
              <option value="open">Open</option>
              <option value="escalated">Escalated</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>

          <div className="space-y-1.5 max-h-[500px] overflow-y-auto">
            {isLoading ? (
              <p className="text-xs text-muted-foreground py-6 text-center">Loading conversations...</p>
            ) : filtered.length === 0 ? (
              <p className="text-xs text-muted-foreground py-6 text-center">
                No WhatsApp conversations recorded for this branch yet.
              </p>
            ) : (
              filtered.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelected(c)}
                  className={`w-full text-left p-3 rounded-xl border text-xs transition-all space-y-1 cursor-pointer ${
                    selected?.id === c.id
                      ? "bg-primary/10 border-primary/40"
                      : "bg-card hover:bg-muted/60 border-border"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-foreground">{c.customer_phone}</span>
                    {c.unread_count > 0 && <PortalBadge variant="primary">{c.unread_count}</PortalBadge>}
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                    <span className="capitalize">{c.status}</span>
                    <span>{c.is_within_24h_window ? "24h Window Open" : "Template Only"}</span>
                  </div>
                </button>
              ))
            )}
          </div>
        </PortalCard>

        <PortalCard className="lg:col-span-2 p-5 flex flex-col justify-between min-h-[460px] space-y-4">
          {!selected ? (
            <div className="py-16 text-center text-xs text-muted-foreground">
              Select a conversation to view message history and reply.
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <MessageCircle className="w-4 h-4 text-primary" />
                  <div>
                    <h2 className="text-sm font-bold text-foreground">{selected.customer_phone}</h2>
                    <p className="text-[11px] text-muted-foreground capitalize">
                      Status: {selected.status} · {selected.is_within_24h_window ? "24h Active" : "Window Closed"}
                    </p>
                  </div>
                </div>
                <PortalBadge variant={selected.status === "escalated" ? "warning" : "success"}>
                  {selected.status}
                </PortalBadge>
              </div>

              <div className="flex-1 space-y-2.5 max-h-[340px] overflow-y-auto pr-1">
                {messages.length === 0 ? (
                  <p className="text-xs text-muted-foreground py-8 text-center">No messages in thread.</p>
                ) : (
                  messages.map((m) => (
                    <div
                      key={m.id}
                      className={`p-3 rounded-xl text-xs max-w-[85%] ${
                        m.direction === "outbound"
                          ? "ml-auto bg-primary/10 border border-primary/20 text-foreground"
                          : "mr-auto bg-muted/60 border border-border text-foreground"
                      }`}
                    >
                      <p className="whitespace-pre-wrap">{m.content_text || m.template_name || "[Message]"}</p>
                      <p className="text-[10px] text-muted-foreground mt-1">
                        {m.direction} · {m.status} · {new Date(m.created_at).toLocaleTimeString()}
                      </p>
                    </div>
                  ))
                )}
              </div>

              {canReply ? (
                <form onSubmit={handleSendReply} className="flex gap-2 pt-2 border-t border-border">
                  <PortalInput
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    placeholder={
                      selected.is_within_24h_window
                        ? "Type a reply to customer..."
                        : "24h window closed — template required"
                    }
                    disabled={!selected.is_within_24h_window || isSending}
                  />
                  <PortalButton
                    type="submit"
                    disabled={!selected.is_within_24h_window || isSending || !replyText.trim()}
                  >
                    <Send className="w-3.5 h-3.5" />
                    Send
                  </PortalButton>
                </form>
              ) : (
                <p className="text-[11px] text-muted-foreground border-t border-border pt-2">
                  Read-only view (requires <code>conversations.reply</code> to send messages).
                </p>
              )}
            </>
          )}
        </PortalCard>
      </div>
    </div>
  );
}
