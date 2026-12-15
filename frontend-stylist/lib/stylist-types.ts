export interface AppointmentServiceItem {
  id: string;
  service_id: string;
  service_name?: string | null;
  staff_id: string;
  staff_name?: string | null;
  starts_at: string;
  ends_at: string;
  duration_min: number;
  price: string | number;
  status: string;
}

export interface StatusHistoryItem {
  id: string;
  from_status?: string | null;
  to_status: string;
  changed_by_type: string;
  reason?: string | null;
  created_at: string;
}

export interface StylistAppointment {
  id: string;
  branch_id: string;
  branch_name?: string | null;
  customer_id: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  status: string;
  source: string;
  start_at: string;
  end_at: string;
  grand_total: string | number;
  advance_required: string | number;
  advance_paid: string | number;
  balance_due: string | number;
  notes?: string | null;
  version: number;
  services_count: number;
  primary_service_name?: string | null;
  primary_staff_name?: string | null;
  primary_staff_id?: string | null;
  services: AppointmentServiceItem[];
  created_at: string;
  updated_at: string;
}

export interface StylistAppointmentDetail extends StylistAppointment {
  subtotal: string | number;
  discount_total: string | number;
  surge_total: string | number;
  tax_total: string | number;
  wallet_applied: string | number;
  cancelled_at?: string | null;
  cancel_reason?: string | null;
  completed_at?: string | null;
  status_history: StatusHistoryItem[];
}

export interface StylistNotificationItem {
  id: string;
  appointment_id: string;
  event_type: string;
  title: string;
  message: string;
  source: string;
  status: string;
  customer_name: string;
  service_name: string;
  start_at?: string | null;
  created_at?: string | null;
}

export interface StaffScheduleSlot {
  id: string;
  weekday: number;
  start_time: string;
  end_time: string;
  kind: string;
  valid_from?: string | null;
  valid_to?: string | null;
}

export interface StaffLeaveItem {
  id: string;
  start_date: string;
  end_date: string;
  leave_type?: string | null;
  status: string;
  reason?: string | null;
}

export interface StaffProfileMe {
  id: string;
  branch_id: string;
  user_id?: string | null;
  display_name: string;
  designation?: string | null;
  bio?: string | null;
  is_active: boolean;
  is_bookable: boolean;
  schedules: StaffScheduleSlot[];
  leave_records: StaffLeaveItem[];
}

export function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function fmtTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function fmtDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function localDateISO(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function appointmentDateISO(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function totalDurationMin(appt: Pick<StylistAppointment, "services" | "start_at" | "end_at">): number {
  if (appt.services && appt.services.length > 0) {
    const sum = appt.services.reduce((acc, s) => acc + Number(s.duration_min || 0), 0);
    if (sum > 0) return sum;
  }
  if (appt.start_at && appt.end_at) {
    const diff = Math.round((new Date(appt.end_at).getTime() - new Date(appt.start_at).getTime()) / 60_000);
    if (diff > 0) return diff;
  }
  return 30;
}

export function statusLabel(status: string): string {
  switch (status) {
    case "pending_payment":
      return "Pending Deposit";
    case "in_service":
      return "In Progress";
    case "checked_in":
      return "Checked In";
    case "no_show":
      return "No Show";
    default:
      return status.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }
}

export function statusBadgeVariant(status: string): "success" | "neutral" | "primary" | "warning" {
  switch (status) {
    case "completed":
      return "success";
    case "in_service":
    case "checked_in":
    case "confirmed":
      return "primary";
    case "pending_payment":
    case "cancelled":
    case "no_show":
      return "warning";
    default:
      return "neutral";
  }
}

export function sourceLabel(source?: string | null): string {
  if (!source) return "Online";
  if (source === "walk_in") return "Walk-in";
  if (source === "whatsapp") return "WhatsApp";
  if (source === "online" || source === "web") return "Online";
  return source.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function paymentSummaryBadge(appt: Pick<StylistAppointment, "grand_total" | "advance_paid" | "balance_due" | "status">) {
  const total = Number(appt.grand_total || 0);
  const paid = Number(appt.advance_paid || 0);
  const due = Number(appt.balance_due || 0);
  if (appt.status === "cancelled") {
    return { label: "Cancelled", variant: "neutral" as const };
  }
  if (due <= 0.009 || (total > 0 && paid >= total)) {
    return { label: "Paid", variant: "success" as const };
  }
  if (paid > 0) {
    return { label: `Partial (${fmtInr(due)} due)`, variant: "warning" as const };
  }
  return { label: `Pending (${fmtInr(due)})`, variant: "warning" as const };
}

export const APPT_SYNC_CHANNEL = "salon360_appt_sync";

export function broadcastAppointmentSync(appointmentId?: string) {
  if (typeof window === "undefined") return;
  try {
    const ch = new BroadcastChannel(APPT_SYNC_CHANNEL);
    ch.postMessage({ type: "appointment_updated", appointmentId, ts: Date.now() });
    ch.close();
  } catch {
    // BroadcastChannel unavailable in older environments
  }
}
