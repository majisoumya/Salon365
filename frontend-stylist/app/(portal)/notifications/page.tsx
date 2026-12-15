"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalPageHeader,
  PortalSkeletonCard,
  usePortalAuth,
} from "@salon360/portal-shared";
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  CheckCheck,
  Lock,
  RefreshCw,
} from "lucide-react";
import {
  APPT_SYNC_CHANNEL,
  fmtDateTime,
  fmtTime,
  sourceLabel,
  statusBadgeVariant,
  statusLabel,
  StylistNotificationItem,
} from "@/lib/stylist-types";

export default function StylistNotificationsPage() {
  const { user, activeBranch, hasPermission, apiFetch } = usePortalAuth();
  const branchId = activeBranch?.id;
  const canRead = hasPermission("appointments.read", branchId);

  const [events, setEvents] = useState<StylistNotificationItem[]>([]);
  const [readIds, setReadIds] = useState<Set<string>>(new Set());
  const [filterMode, setFilterMode] = useState<"all" | "unread">("all");
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const storageKey = user ? `salon360_stylist_notif_read_${user.id}` : null;

  useEffect(() => {
    if (!storageKey) return;
    try {
      const saved = localStorage.getItem(storageKey);
      if (saved) setReadIds(new Set(JSON.parse(saved)));
    } catch {
      // Ignore storage parse error
    }
  }, [storageKey]);

  const persistRead = (next: Set<string>) => {
    setReadIds(next);
    if (storageKey) {
      try {
        localStorage.setItem(storageKey, JSON.stringify(Array.from(next)));
      } catch {
        // Ignore
      }
    }
  };

  const loadNotifications = useCallback(
    async (opts?: { silent?: boolean }) => {
      if (!canRead) {
        setIsLoading(false);
        return;
      }
      if (!opts?.silent) setIsLoading(true);
      setErrorMsg(null);
      try {
        const q = branchId ? `?branch_id=${branchId}&limit=50` : "?limit=50";
        const res = await apiFetch(`/appointments/stylist/notifications${q}`);
        if (!res.ok) throw new Error(`Failed to load notifications (${res.status})`);
        setEvents(await res.json());
      } catch (err: any) {
        if (!opts?.silent) setErrorMsg(err?.message || "Failed to load notifications.");
      } finally {
        if (!opts?.silent) setIsLoading(false);
      }
    },
    [branchId, canRead, apiFetch]
  );

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications]);

  useEffect(() => {
    if (!canRead) return;
    let bc: BroadcastChannel | null = null;
    try {
      bc = new BroadcastChannel(APPT_SYNC_CHANNEL);
      bc.onmessage = () => loadNotifications({ silent: true });
    } catch {
      // Ignore
    }
    const timer = setInterval(() => loadNotifications({ silent: true }), 12_000);
    return () => {
      bc?.close();
      clearInterval(timer);
    };
  }, [canRead, loadNotifications]);

  if (!canRead) {
    return (
      <PortalCard className="p-8 text-center space-y-2 border-amber-200 bg-amber-50/40">
        <Lock className="w-8 h-8 text-amber-600 mx-auto" />
        <h1 className="text-base font-bold text-foreground">Access Denied</h1>
        <p className="text-xs text-muted-foreground">Missing <code>appointments.read</code> permission.</p>
      </PortalCard>
    );
  }

  const unreadCount = events.filter((e) => !readIds.has(e.id)).length;
  const visible = filterMode === "unread" ? events.filter((e) => !readIds.has(e.id)) : events;

  return (
    <div className="space-y-6">
      <PortalPageHeader
        title="Notifications"
        description="Real-time updates for new bookings, walk-ins, reschedules, and cancellations assigned to you."
        badge={
          <PortalBadge variant={unreadCount > 0 ? "primary" : "neutral"}>
            {unreadCount} unread
          </PortalBadge>
        }
        actions={
          <div className="flex items-center gap-2">
            <PortalButton
              variant="outline"
              onClick={() => persistRead(new Set(events.map((e) => e.id)))}
              disabled={unreadCount === 0}
            >
              <CheckCheck className="w-3.5 h-3.5" />
              Mark All Read
            </PortalButton>
            <PortalButton variant="outline" onClick={() => loadNotifications()} disabled={isLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </PortalButton>
          </div>
        }
      />

      {errorMsg && (
        <PortalCard className="p-4 border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/30 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-rose-700 dark:text-rose-300">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <PortalButton variant="outline" onClick={() => loadNotifications()}>Retry</PortalButton>
        </PortalCard>
      )}

      <div className="flex items-center gap-2">
        {(["all", "unread"] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setFilterMode(m)}
            className={`px-3 py-1.5 rounded-xl text-xs font-semibold border cursor-pointer ${
              filterMode === m
                ? "bg-primary text-primary-foreground border-primary"
                : "bg-card text-muted-foreground border-border"
            }`}
          >
            {m === "all" ? `All (${events.length})` : `Unread (${unreadCount})`}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          <PortalSkeletonCard />
          <PortalSkeletonCard />
        </div>
      ) : visible.length === 0 ? (
        <PortalCard className="p-10 text-center space-y-2">
          <Bell className="w-8 h-8 text-muted-foreground mx-auto opacity-60" />
          <p className="text-sm font-semibold text-foreground">No notifications</p>
        </PortalCard>
      ) : (
        <div className="space-y-2.5">
          {visible.map((ev) => {
            const isUnread = !readIds.has(ev.id);
            return (
              <PortalCard
                key={ev.id}
                className={`p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                  isUnread ? "border-primary/40 bg-primary/5" : ""
                }`}
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {isUnread && <span className="w-2 h-2 rounded-full bg-primary" />}
                    <span className="text-xs font-bold text-foreground">{ev.title}</span>
                    <PortalBadge variant={statusBadgeVariant(ev.status)}>
                      {statusLabel(ev.status)}
                    </PortalBadge>
                    <PortalBadge variant="neutral">{sourceLabel(ev.source)}</PortalBadge>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {ev.message}{" "}
                    {ev.start_at ? `Appointment at ${fmtTime(ev.start_at)}` : ""}
                  </p>
                  <p className="text-[11px] text-muted-foreground">{fmtDateTime(ev.created_at)}</p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {isUnread && (
                    <PortalButton
                      variant="outline"
                      onClick={() => {
                        const next = new Set(readIds);
                        next.add(ev.id);
                        persistRead(next);
                      }}
                    >
                      Mark Read
                    </PortalButton>
                  )}
                  <Link
                    href={`/appointments/${ev.appointment_id}`}
                    onClick={() => {
                      const next = new Set(readIds);
                      next.add(ev.id);
                      persistRead(next);
                    }}
                  >
                    <PortalButton variant="primary">
                      Open
                      <ArrowRight className="w-3.5 h-3.5" />
                    </PortalButton>
                  </Link>
                </div>
              </PortalCard>
            );
          })}
        </div>
      )}
    </div>
  );
}
