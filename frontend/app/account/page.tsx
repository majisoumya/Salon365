"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  Camera,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  CreditCard,
  Download,
  History,
  Loader2,
  LogOut,
  MapPin,
  RefreshCw,
  Scissors,
  Search,
  ShieldCheck,
  Sparkles,
  Tag,
  User,
  Wallet,
  XCircle,
} from "lucide-react";
import { CustomerCoupon, useCustomerAuth } from "@/lib/customer-auth-context";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

interface WalletCreditLot {
  id: string;
  tx_type: string;
  amount: string;
  remaining_amount: string;
  reason?: string | null;
  expires_at?: string | null;
  created_at: string;
}

interface WalletTransactionItem {
  id: string;
  tx_type: string;
  amount: string;
  remaining_amount: string;
  reason?: string | null;
  expires_at?: string | null;
  created_at: string;
}

interface WalletSummary {
  id: string;
  organization_id?: string;
  customer_id: string;
  cached_balance: string;
  currency: string;
  active_lots: WalletCreditLot[];
  transactions: WalletTransactionItem[];
}

interface BookingServiceLine {
  id: string;
  service_id: string;
  service_name: string;
  staff_id: string;
  staff_name: string;
  starts_at: string;
  ends_at: string;
  duration_min: number;
  price: string;
  status: string;
}

interface BookingTimelineEvent {
  from_status?: string | null;
  to_status: string;
  changed_by_type: string;
  reason?: string | null;
  created_at: string;
}

interface TrackingStep {
  key: string;
  label: string;
  completed: boolean;
  current: boolean;
  timestamp?: string | null;
}

interface CustomerBooking {
  id: string;
  booking_reference: string;
  branch_id: string;
  branch_name: string;
  branch_address?: string | null;
  branch_phone?: string | null;
  branch_timezone: string;
  status: string;
  status_label: string;
  source: string;
  start_at: string;
  end_at: string;
  subtotal: string;
  discount_total: string;
  surge_total: string;
  tax_total: string;
  grand_total: string;
  wallet_applied: string;
  advance_required: string;
  advance_paid: string;
  balance_due: string;
  notes?: string | null;
  cancel_reason?: string | null;
  cancelled_at?: string | null;
  completed_at?: string | null;
  latest_payment_status?: string | null;
  payment_url?: string | null;
  calendar_ics_url: string;
  services: BookingServiceLine[];
  status_history: BookingTimelineEvent[];
  tracking_steps: TrackingStep[];
  created_at: string;
}

function formatLocalDateTime(iso: string, tz: string = "Asia/Kolkata") {
  try {
    return new Date(iso).toLocaleString("en-IN", {
      timeZone: tz,
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return new Date(iso).toLocaleString();
  }
}

async function compressImageToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const maxSize = 320;
        let width = img.width;
        let height = img.height;
        if (width > height && width > maxSize) {
          height = Math.round((height * maxSize) / width);
          width = maxSize;
        } else if (height > maxSize) {
          width = Math.round((width * maxSize) / height);
          height = maxSize;
        }
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          reject(new Error("Could not process image."));
          return;
        }
        ctx.drawImage(img, 0, 0, width, height);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.onerror = () => reject(new Error("Invalid image file."));
      img.src = String(reader.result);
    };
    reader.onerror = () => reject(new Error("Unable to read image file."));
    reader.readAsDataURL(file);
  });
}

export default function CustomerAccountPage() {
  const {
    customer,
    isLoading: authLoading,
    openAuthModal,
    updateProfile,
    refreshProfile,
    logout,
    getAuthHeaders,
  } = useCustomerAuth();

  const [activeTab, setActiveTab] = useState<"bookings" | "wallet" | "profile">("bookings");
  const [bookings, setBookings] = useState<CustomerBooking[]>([]);
  const [wallet, setWallet] = useState<WalletSummary | null>(null);
  const [coupons, setCoupons] = useState<CustomerCoupon[]>([]);
  const [loadingData, setLoadingData] = useState<boolean>(false);
  const [bookingFilter, setBookingFilter] = useState<"all" | "upcoming" | "past" | "cancelled">("all");
  const [bookingSearch, setBookingSearch] = useState<string>("");
  const [expandedTimelineId, setExpandedTimelineId] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);

  // Profile Edit State
  const [profileForm, setProfileForm] = useState({
    full_name: "",
    email: "",
    gender: "",
    date_of_birth: "",
    profile_image_url: "",
    allergies_sensitivities: "",
    is_sensitive: false,
    whatsapp_opt_in: true,
    marketing_opt_in: false,
  });
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileMessage, setProfileMessage] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    if (customer) {
      setProfileForm({
        full_name: customer.full_name || "",
        email: customer.email || "",
        gender: customer.gender || "",
        date_of_birth: customer.date_of_birth || "",
        profile_image_url: customer.profile_image_url || "",
        allergies_sensitivities: customer.allergies_sensitivities || "",
        is_sensitive: Boolean(customer.is_sensitive),
        whatsapp_opt_in: customer.whatsapp_opt_in,
        marketing_opt_in: customer.marketing_opt_in,
      });
    }
  }, [customer]);

  const loadAccountData = useCallback(async () => {
    if (!customer) return;
    setLoadingData(true);
    try {
      const headers = getAuthHeaders();
      const [bookRes, walRes, coupRes] = await Promise.all([
        fetch(`${API_BASE_URL}/public/customer/bookings`, { headers, credentials: "include" }),
        fetch(`${API_BASE_URL}/public/customer/wallet`, { headers, credentials: "include" }),
        fetch(`${API_BASE_URL}/public/customer/coupons`, { headers, credentials: "include" }),
      ]);
      if (bookRes.ok) setBookings(await bookRes.json());
      if (walRes.ok) setWallet(await walRes.json());
      if (coupRes.ok) setCoupons(await coupRes.json());
    } finally {
      setLoadingData(false);
    }
  }, [customer, getAuthHeaders]);

  useEffect(() => {
    if (customer) {
      loadAccountData();
    }
  }, [customer, loadAccountData]);

  const filteredBookings = useMemo(() => {
    const nowMs = Date.now();
    const q = bookingSearch.trim().toLowerCase();
    return bookings.filter((b) => {
      const isCancelled = b.status === "cancelled" || b.status === "no_show";
      const isUpcoming =
        !isCancelled &&
        b.status !== "completed" &&
        new Date(b.start_at).getTime() >= nowMs - 3600 * 1000;
      const isPast = b.status === "completed" || (!isCancelled && !isUpcoming);

      if (bookingFilter === "upcoming" && !isUpcoming) return false;
      if (bookingFilter === "past" && !isPast) return false;
      if (bookingFilter === "cancelled" && !isCancelled) return false;

      if (!q) return true;
      const svcMatch = b.services.some(
        (s) =>
          s.service_name.toLowerCase().includes(q) || s.staff_name.toLowerCase().includes(q)
      );
      return (
        b.booking_reference.toLowerCase().includes(q) ||
        b.branch_name.toLowerCase().includes(q) ||
        svcMatch
      );
    });
  }, [bookings, bookingFilter, bookingSearch]);

  const handleImageFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setProfileMessage(null);
    try {
      const dataUrl = await compressImageToDataUrl(file);
      setProfileForm((prev) => ({ ...prev, profile_image_url: dataUrl }));
      const updated = await updateProfile({ profile_image_url: dataUrl });
      if (updated) {
        setProfileMessage({ type: "ok", text: "Profile photo updated!" });
      }
    } catch (err: any) {
      setProfileMessage({ type: "err", text: err?.message || "Could not upload image." });
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileMessage(null);
    try {
      await updateProfile({
        full_name: profileForm.full_name.trim(),
        email: profileForm.email.trim() || null,
        gender: profileForm.gender || null,
        date_of_birth: profileForm.date_of_birth || null,
        profile_image_url: profileForm.profile_image_url.trim() || null,
        allergies_sensitivities: profileForm.allergies_sensitivities.trim() || null,
        is_sensitive: profileForm.is_sensitive,
        whatsapp_opt_in: profileForm.whatsapp_opt_in,
        marketing_opt_in: profileForm.marketing_opt_in,
      });
      setProfileMessage({ type: "ok", text: "Your profile details have been saved." });
    } catch (err: any) {
      setProfileMessage({ type: "err", text: err?.message || "Failed to save profile." });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleCopyText = (val: string) => {
    if (typeof navigator !== "undefined") {
      navigator.clipboard.writeText(val);
      setCopiedCode(val);
      setTimeout(() => setCopiedCode(null), 1800);
    }
  };

  const activeLots = Array.isArray(wallet?.active_lots) ? wallet.active_lots : [];
  const walletTransactions = Array.isArray(wallet?.transactions) ? wallet.transactions : [];
  const displayBalance = wallet?.cached_balance ?? customer?.wallet_balance ?? 0;

  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground">
      {/* Header */}
      <header className="sticky top-0 z-40 border-b border-border/80 bg-card/85 backdrop-blur-md">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
              <span className="hidden sm:inline">Back to Salon</span>
            </Link>
            <span className="text-border">|</span>
            <span className="font-extrabold text-sm sm:text-base tracking-tight">
              My Guest Profile &amp; Bookings
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <Link
              href="/book"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold shadow-subtle hover:opacity-95 transition-opacity"
            >
              <Calendar className="w-3.5 h-3.5" />
              <span>Book Appointment</span>
            </Link>
            {customer && (
              <button
                type="button"
                onClick={logout}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-border bg-card text-xs font-semibold text-muted-foreground hover:text-foreground transition-colors"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Sign Out</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-6xl mx-auto w-full px-4 sm:px-6 py-8 space-y-6">
        {authLoading ? (
          <div className="py-24 flex flex-col items-center justify-center gap-3 text-muted-foreground">
            <Loader2 className="w-7 h-7 animate-spin text-primary" />
            <p className="text-xs font-medium">Loading your salon profile...</p>
          </div>
        ) : !customer ? (
          <div className="max-w-lg mx-auto rounded-3xl border border-border bg-card p-8 text-center space-y-5 shadow-card my-10">
            <div className="w-14 h-14 rounded-2xl bg-accent text-accent-foreground flex items-center justify-center mx-auto">
              <User className="w-7 h-7" />
            </div>
            <div className="space-y-2">
              <h1 className="text-2xl font-extrabold tracking-tight">
                Sign In to Access Your Wallet &amp; Bookings
              </h1>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Track upcoming appointments live, view past treatments, upload your profile photo,
                redeem your salon wallet balance, and grab active promo coupon codes.
              </p>
            </div>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
              <button
                type="button"
                onClick={() => openAuthModal("login")}
                className="w-full sm:w-auto px-6 py-3 rounded-xl bg-primary text-primary-foreground font-semibold text-sm shadow-subtle hover:opacity-95"
              >
                Sign In to Account
              </button>
              <button
                type="button"
                onClick={() => openAuthModal("register")}
                className="w-full sm:w-auto px-6 py-3 rounded-xl border border-border bg-background font-semibold text-sm hover:bg-muted/70"
              >
                Create / Claim Account
              </button>
            </div>
          </div>
        ) : (
          <>
            {/* Customer Profile Hero Summary */}
            <section className="rounded-3xl border border-border bg-card p-6 sm:p-8 shadow-subtle flex flex-col lg:flex-row lg:items-center justify-between gap-6">
              <div className="flex flex-col sm:flex-row sm:items-center gap-5">
                <div className="relative shrink-0 self-start">
                  {customer.profile_image_url ? (
                    <img
                      src={customer.profile_image_url}
                      alt={customer.full_name}
                      className="w-20 h-20 rounded-3xl object-cover border-2 border-primary/30 shadow-card"
                    />
                  ) : (
                    <div className="w-20 h-20 rounded-3xl bg-accent text-accent-foreground flex items-center justify-center text-2xl font-black border border-border">
                      {customer.full_name.charAt(0).toUpperCase()}
                    </div>
                  )}
                  <label
                    title="Upload profile photo"
                    className="absolute -bottom-1.5 -right-1.5 w-8 h-8 rounded-full bg-primary text-primary-foreground flex items-center justify-center shadow-card cursor-pointer hover:opacity-95"
                  >
                    <Camera className="w-4 h-4" />
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={handleImageFileChange}
                    />
                  </label>
                </div>

                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h1 className="text-2xl font-extrabold tracking-tight">{customer.full_name}</h1>
                    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-accent text-accent-foreground uppercase">
                      {customer.loyalty_tier} Guest
                    </span>
                  </div>
                  <p className="text-xs sm:text-sm text-muted-foreground">
                    {customer.phone_e164}
                    {customer.email ? ` • ${customer.email}` : ""}
                  </p>
                  <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
                    {customer.referral_code && (
                      <button
                        type="button"
                        onClick={() => handleCopyText(customer.referral_code || "")}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-secondary text-secondary-foreground font-semibold hover:bg-muted transition-colors"
                      >
                        <Sparkles className="w-3.5 h-3.5 text-primary" />
                        Referral: {customer.referral_code}
                        {copiedCode === customer.referral_code ? (
                          <Check className="w-3 h-3 text-emerald-600" />
                        ) : (
                          <Copy className="w-3 h-3" />
                        )}
                      </button>
                    )}
                    <span className="text-muted-foreground">
                      Loyalty Points: <strong className="text-foreground">{customer.loyalty_points}</strong>
                    </span>
                  </div>
                </div>
              </div>

              {/* Wallet & Bookings Quick Stats */}
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 shrink-0">
                <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4">
                  <span className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-400 flex items-center gap-1">
                    <Wallet className="w-3.5 h-3.5" /> Wallet Balance
                  </span>
                  <div className="text-xl font-black text-emerald-700 dark:text-emerald-300 mt-1">
                    ₹{Number(displayBalance).toLocaleString("en-IN")}
                  </div>
                </div>

                <div className="rounded-2xl border border-border bg-background p-4">
                  <span className="text-[11px] font-semibold text-muted-foreground block">
                    Total Bookings
                  </span>
                  <div className="text-xl font-black text-foreground mt-1">
                    {bookings.length || customer.total_bookings}
                  </div>
                </div>

                <div className="col-span-2 sm:col-span-1 rounded-2xl border border-border bg-background p-4 flex flex-col justify-between">
                  <span className="text-[11px] font-semibold text-muted-foreground block">
                    Active Coupons
                  </span>
                  <div className="text-xl font-black text-primary mt-1">{coupons.length}</div>
                </div>
              </div>
            </section>

            {/* Navigation Tabs */}
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab("bookings")}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all ${
                    activeTab === "bookings"
                      ? "bg-primary text-primary-foreground shadow-subtle"
                      : "bg-card border border-border text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Calendar className="w-4 h-4" />
                  <span>My Bookings &amp; Tracker</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("wallet")}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all ${
                    activeTab === "wallet"
                      ? "bg-primary text-primary-foreground shadow-subtle"
                      : "bg-card border border-border text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Wallet className="w-4 h-4" />
                  <span>Wallet &amp; Coupons</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("profile")}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all ${
                    activeTab === "profile"
                      ? "bg-primary text-primary-foreground shadow-subtle"
                      : "bg-card border border-border text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <User className="w-4 h-4" />
                  <span>Profile &amp; Photo</span>
                </button>
              </div>

              <button
                type="button"
                onClick={async () => {
                  await refreshProfile();
                  await loadAccountData();
                }}
                disabled={loadingData}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loadingData ? "animate-spin" : ""}`} />
                <span>Refresh Live Status</span>
              </button>
            </div>

            {/* TAB 1: MY BOOKINGS & LIVE TRACKER */}
            {activeTab === "bookings" && (
              <section className="space-y-5">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    {(
                      [
                        ["all", "All Bookings"],
                        ["upcoming", "Upcoming"],
                        ["past", "Previous Visits"],
                        ["cancelled", "Cancelled"],
                      ] as const
                    ).map(([key, label]) => (
                      <button
                        key={key}
                        type="button"
                        onClick={() => setBookingFilter(key)}
                        className={`px-3.5 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
                          bookingFilter === key
                            ? "bg-primary text-primary-foreground border-primary"
                            : "bg-card border-border text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  <div className="relative w-full sm:w-64">
                    <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={bookingSearch}
                      onChange={(e) => setBookingSearch(e.target.value)}
                      placeholder="Track ref, service, stylist..."
                      className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-border bg-card focus:outline-none focus:ring-2 focus:ring-primary"
                    />
                  </div>
                </div>

                {loadingData && bookings.length === 0 ? (
                  <div className="py-12 text-center text-xs text-muted-foreground">
                    Loading your bookings and status timeline...
                  </div>
                ) : filteredBookings.length === 0 ? (
                  <div className="rounded-3xl border border-border bg-card p-10 text-center space-y-4">
                    <Scissors className="w-8 h-8 text-primary mx-auto opacity-80" />
                    <div className="space-y-1">
                      <h3 className="font-bold text-base">No bookings match this filter</h3>
                      <p className="text-xs text-muted-foreground">
                        Ready for a haircut, spa facial, or styling session? Reserve your slot online.
                      </p>
                    </div>
                    <Link
                      href="/book"
                      className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
                    >
                      Book an Appointment <ArrowRight className="w-4 h-4" />
                    </Link>
                  </div>
                ) : (
                  <div className="space-y-5">
                    {filteredBookings.map((appt) => {
                      const isCancelled = appt.status === "cancelled" || appt.status === "no_show";
                      const primarySvc = appt.services[0];
                      const showTimeline = expandedTimelineId === appt.id;

                      return (
                        <div
                          key={appt.id}
                          className="rounded-3xl border border-border bg-card p-5 sm:p-6 shadow-subtle space-y-5"
                        >
                          {/* Top Booking Header */}
                          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/70 pb-4">
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-xs font-extrabold px-2.5 py-0.5 rounded-lg bg-secondary text-secondary-foreground">
                                  {appt.booking_reference}
                                </span>
                                <span
                                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                                    isCancelled
                                      ? "bg-rose-500/15 text-rose-700 dark:text-rose-400"
                                      : appt.status === "completed"
                                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                                      : appt.status === "pending_payment"
                                      ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                                      : "bg-primary/15 text-primary"
                                  }`}
                                >
                                  {appt.status_label}
                                </span>
                                <span className="text-xs text-muted-foreground flex items-center gap-1">
                                  <MapPin className="w-3.5 h-3.5" /> {appt.branch_name}
                                </span>
                              </div>
                              <h3 className="text-lg font-extrabold text-foreground">
                                {appt.services.map((s) => s.service_name).join(" + ") || "Salon Visit"}
                              </h3>
                              <p className="text-xs text-muted-foreground flex flex-wrap items-center gap-3">
                                <span className="inline-flex items-center gap-1 font-semibold text-foreground">
                                  <Clock className="w-3.5 h-3.5 text-primary" />
                                  {formatLocalDateTime(appt.start_at, appt.branch_timezone)}
                                </span>
                                {primarySvc && <span>Stylist: {primarySvc.staff_name}</span>}
                              </p>
                            </div>

                            <div className="flex flex-wrap items-center gap-2">
                              {appt.payment_url && appt.status === "pending_payment" && (
                                <a
                                  href={appt.payment_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-amber-500 text-white text-xs font-bold shadow-subtle hover:opacity-95"
                                >
                                  <CreditCard className="w-3.5 h-3.5" /> Pay Deposit
                                </a>
                              )}
                              <a
                                href={`${API_BASE_URL.replace(/\/api\/v1$/, "")}${appt.calendar_ics_url}`}
                                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-border bg-background text-xs font-semibold hover:bg-muted/70"
                              >
                                <Download className="w-3.5 h-3.5" /> Calendar
                              </a>
                              {primarySvc && (
                                <Link
                                  href={`/book?branchId=${encodeURIComponent(appt.branch_id)}&serviceId=${encodeURIComponent(
                                    primarySvc.service_id
                                  )}`}
                                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-border bg-background text-xs font-semibold hover:bg-muted/70"
                                >
                                  Rebook <ArrowRight className="w-3.5 h-3.5" />
                                </Link>
                              )}
                            </div>
                          </div>

                          {/* Live Visual Booking Tracker Stepper */}
                          <div className="space-y-2.5">
                            <div className="flex items-center justify-between text-xs">
                              <span className="font-bold text-foreground flex items-center gap-1.5">
                                <ShieldCheck className="w-4 h-4 text-primary" /> Live Booking Tracker
                              </span>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedTimelineId(showTimeline ? null : appt.id)
                                }
                                className="text-xs font-semibold text-primary hover:underline"
                              >
                                {showTimeline ? "Hide Full Activity Log" : "View Activity Log"}
                              </button>
                            </div>

                            <div
                              className={`grid gap-2 ${
                                appt.tracking_steps.length === 2
                                  ? "grid-cols-2"
                                  : "grid-cols-2 sm:grid-cols-5"
                              }`}
                            >
                              {appt.tracking_steps.map((step) => (
                                <div
                                  key={step.key}
                                  className={`rounded-xl border p-3 text-xs transition-all ${
                                    step.current
                                      ? isCancelled
                                        ? "border-rose-500/40 bg-rose-500/10"
                                        : "border-primary bg-primary/10 ring-1 ring-primary/30"
                                      : step.completed
                                      ? "border-emerald-500/30 bg-emerald-500/5"
                                      : "border-border bg-background/60 opacity-65"
                                  }`}
                                >
                                  <div className="flex items-center gap-1.5 font-bold">
                                    {step.completed ? (
                                      isCancelled && step.current ? (
                                        <XCircle className="w-3.5 h-3.5 text-rose-500 shrink-0" />
                                      ) : (
                                        <CheckCircle2
                                          className={`w-3.5 h-3.5 shrink-0 ${
                                            step.current ? "text-primary animate-pulse" : "text-emerald-600"
                                          }`}
                                        />
                                      )
                                    ) : (
                                      <Clock className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                                    )}
                                    <span className="truncate">{step.label}</span>
                                  </div>
                                  <p className="text-[10px] text-muted-foreground mt-1 truncate">
                                    {step.timestamp
                                      ? formatLocalDateTime(step.timestamp, appt.branch_timezone)
                                      : "Pending"}
                                  </p>
                                </div>
                              ))}
                            </div>

                            {showTimeline && appt.status_history.length > 0 && (
                              <div className="rounded-xl bg-muted/40 border border-border/70 p-3.5 space-y-2 text-xs">
                                {appt.status_history.map((ev, i) => (
                                  <div key={i} className="flex items-start justify-between gap-3">
                                    <div>
                                      <span className="font-bold uppercase text-[11px] text-foreground">
                                        {ev.to_status.replace("_", " ")}
                                      </span>
                                      {ev.reason && (
                                        <span className="text-muted-foreground"> — {ev.reason}</span>
                                      )}
                                    </div>
                                    <span className="text-[11px] text-muted-foreground shrink-0">
                                      {formatLocalDateTime(ev.created_at, appt.branch_timezone)}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>

                          {/* Financial & Wallet Breakdown */}
                          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-3 border-t border-border/70 text-xs">
                            <div>
                              <span className="text-muted-foreground block">Service Total</span>
                              <span className="font-mono font-bold">₹{appt.subtotal}</span>
                            </div>
                            <div>
                              <span className="text-muted-foreground block">Coupon / Discount</span>
                              <span className="font-mono font-bold text-emerald-600">
                                -₹{appt.discount_total}
                              </span>
                            </div>
                            <div>
                              <span className="text-muted-foreground block">Wallet Deducted</span>
                              <span className="font-mono font-bold text-emerald-600">
                                -₹{appt.wallet_applied}
                              </span>
                            </div>
                            <div>
                              <span className="text-muted-foreground block">Paid Online</span>
                              <span className="font-mono font-bold">₹{appt.advance_paid}</span>
                            </div>
                            <div>
                              <span className="text-muted-foreground block">Balance Due at Salon</span>
                              <span className="font-mono font-extrabold text-foreground">
                                ₹{appt.balance_due}
                              </span>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            )}

            {/* TAB 2: WALLET & COUPONS */}
            {activeTab === "wallet" && (
              <section className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <div className="lg:col-span-7 space-y-6">
                  <div className="rounded-3xl border border-emerald-500/30 bg-emerald-500/10 p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div>
                      <span className="text-xs font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
                        Available Spendable Wallet Balance
                      </span>
                      <div className="text-4xl font-black text-emerald-700 dark:text-emerald-300 mt-1">
                        ₹{Number(displayBalance).toLocaleString("en-IN")}
                      </div>
                      <p className="text-xs text-emerald-800/80 dark:text-emerald-200/80 mt-1">
                        Tick the &ldquo;Apply Wallet Credit&rdquo; box during booking checkout to
                        deduct your balance directly from the appointment price.
                      </p>
                    </div>
                    <Link
                      href="/book"
                      className="shrink-0 inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-emerald-600 text-white text-xs font-bold shadow-subtle hover:bg-emerald-700 transition-colors"
                    >
                      Book &amp; Use Wallet <ArrowRight className="w-4 h-4" />
                    </Link>
                  </div>

                  {/* Active Credit Lots */}
                  {activeLots.length > 0 && (
                    <div className="rounded-2xl border border-border bg-card p-5 space-y-3">
                      <h3 className="font-bold text-sm flex items-center gap-2">
                        <Clock className="w-4 h-4 text-primary" /> Active Credit Lots (FIFO/FEFO Expiry)
                      </h3>
                      <div className="space-y-2">
                        {activeLots.map((lot) => (
                          <div
                            key={lot.id}
                            className="flex items-center justify-between p-3 rounded-xl bg-background border border-border/80 text-xs"
                          >
                            <div>
                              <span className="font-bold text-foreground">
                                {lot.reason || lot.tx_type.replace(/_/g, " ")}
                              </span>
                              <span className="block text-[11px] text-muted-foreground">
                                {lot.expires_at
                                  ? `Expires ${new Date(lot.expires_at).toLocaleDateString("en-IN")}`
                                  : "No expiration"}
                              </span>
                            </div>
                            <span className="font-mono font-extrabold text-emerald-600">
                              ₹{lot.remaining_amount} left
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Transaction History */}
                  <div className="rounded-2xl border border-border bg-card p-5 space-y-3">
                    <h3 className="font-bold text-sm flex items-center gap-2">
                      <History className="w-4 h-4 text-primary" /> Wallet Ledger History
                    </h3>
                    {walletTransactions.length === 0 ? (
                      <p className="text-xs text-muted-foreground py-4">
                        No wallet transactions recorded yet. Cancellations, goodwill credits, and
                        booking redemptions will appear here automatically.
                      </p>
                    ) : (
                      <div className="divide-y divide-border/70">
                        {walletTransactions.map((tx) => {
                          const amt = parseFloat(tx.amount);
                          const isCredit = amt > 0;
                          return (
                            <div
                              key={tx.id}
                              className="py-3 flex items-center justify-between gap-3 text-xs"
                            >
                              <div>
                                <span className="font-semibold text-foreground block">
                                  {tx.reason || tx.tx_type.replace(/_/g, " ")}
                                </span>
                                <span className="text-[11px] text-muted-foreground">
                                  {new Date(tx.created_at).toLocaleString("en-IN")}
                                </span>
                              </div>
                              <span
                                className={`font-mono font-extrabold ${
                                  isCredit ? "text-emerald-600" : "text-rose-600"
                                }`}
                              >
                                {isCredit ? `+₹${tx.amount}` : `-₹${Math.abs(amt).toFixed(2)}`}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>

                {/* Coupons Panel */}
                <div className="lg:col-span-5 space-y-4">
                  <div className="rounded-3xl border border-border bg-card p-6 space-y-4">
                    <div className="space-y-1">
                      <h3 className="font-extrabold text-base flex items-center gap-2">
                        <Tag className="w-4 h-4 text-primary" /> Active Salon Coupon Codes
                      </h3>
                      <p className="text-xs text-muted-foreground">
                        Apply any active promotional code on Step 4 of online booking checkout.
                      </p>
                    </div>

                    {coupons.length === 0 ? (
                      <div className="rounded-2xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
                        No active promotional coupons right now. Check back soon or enter a custom
                        code at booking checkout.
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {coupons.map((c) => (
                          <div
                            key={c.id}
                            className="rounded-2xl border border-primary/20 bg-accent/40 p-4 space-y-2.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-xs font-black px-2.5 py-1 rounded-lg bg-card border border-primary/30 text-primary">
                                {c.code}
                              </span>
                              <span className="text-xs font-extrabold text-emerald-700 dark:text-emerald-400">
                                {c.adjustment_type === "percent"
                                  ? `${c.adjustment_value}% OFF`
                                  : `₹${c.adjustment_value} OFF`}
                              </span>
                            </div>
                            <div>
                              <p className="text-xs font-bold text-foreground">{c.name}</p>
                              {c.description && (
                                <p className="text-[11px] text-muted-foreground mt-0.5">
                                  {c.description}
                                </p>
                              )}
                              {c.valid_to && (
                                <p className="text-[10px] text-muted-foreground mt-1">
                                  Valid through {c.valid_to}
                                </p>
                              )}
                            </div>
                            <div className="flex items-center gap-2 pt-1">
                              <Link
                                href={`/book?promo=${encodeURIComponent(c.code)}`}
                                className="flex-1 text-center py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-95"
                              >
                                Book with Coupon
                              </Link>
                              <button
                                type="button"
                                onClick={() => handleCopyText(c.code)}
                                className="px-3 py-2 rounded-xl border border-border bg-card text-xs font-semibold hover:bg-muted"
                              >
                                {copiedCode === c.code ? "Copied" : "Copy"}
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </section>
            )}

            {/* TAB 3: PROFILE & PHOTO */}
            {activeTab === "profile" && (
              <section className="max-w-3xl">
                <form
                  onSubmit={handleSaveProfile}
                  className="rounded-3xl border border-border bg-card p-6 sm:p-8 space-y-6 shadow-subtle"
                >
                  <div className="space-y-1">
                    <h2 className="text-lg font-extrabold">Personal Profile &amp; Photo</h2>
                    <p className="text-xs text-muted-foreground">
                      Keep your contact info, photo, and hair/skin sensitivity preferences up to date.
                    </p>
                  </div>

                  {profileMessage && (
                    <div
                      className={`p-3.5 rounded-xl text-xs font-semibold border ${
                        profileMessage.type === "ok"
                          ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                          : "bg-destructive/10 border-destructive/20 text-destructive"
                      }`}
                    >
                      {profileMessage.text}
                    </div>
                  )}

                  {/* Image Picker & URL */}
                  <div className="flex flex-col sm:flex-row sm:items-center gap-4 p-4 rounded-2xl bg-background border border-border">
                    {profileForm.profile_image_url ? (
                      <img
                        src={profileForm.profile_image_url}
                        alt={profileForm.full_name}
                        className="w-16 h-16 rounded-2xl object-cover border border-border shrink-0"
                      />
                    ) : (
                      <div className="w-16 h-16 rounded-2xl bg-accent text-accent-foreground flex items-center justify-center font-black text-xl shrink-0">
                        {profileForm.full_name.charAt(0).toUpperCase() || "G"}
                      </div>
                    )}
                    <div className="flex-1 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <label className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold cursor-pointer hover:opacity-95">
                          <Camera className="w-3.5 h-3.5" />
                          <span>Upload Photo</span>
                          <input
                            type="file"
                            accept="image/png,image/jpeg,image/webp"
                            className="hidden"
                            onChange={handleImageFileChange}
                          />
                        </label>
                        {profileForm.profile_image_url && (
                          <button
                            type="button"
                            onClick={() =>
                              setProfileForm((p) => ({ ...p, profile_image_url: "" }))
                            }
                            className="px-3 py-2 rounded-xl border border-border text-xs font-semibold hover:bg-muted"
                          >
                            Remove Photo
                          </button>
                        )}
                      </div>
                      <input
                        type="url"
                        value={
                          profileForm.profile_image_url.startsWith("data:")
                            ? ""
                            : profileForm.profile_image_url
                        }
                        onChange={(e) =>
                          setProfileForm((p) => ({ ...p, profile_image_url: e.target.value }))
                        }
                        placeholder="Or paste an image URL (https://...)"
                        className="w-full px-3 py-2 text-xs rounded-xl border border-border bg-card focus:outline-none focus:ring-2 focus:ring-primary"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div className="space-y-1.5">
                      <label className="text-xs font-semibold text-muted-foreground block">
                        Full Name
                      </label>
                      <input
                        type="text"
                        required
                        minLength={2}
                        value={profileForm.full_name}
                        onChange={(e) =>
                          setProfileForm((p) => ({ ...p, full_name: e.target.value }))
                        }
                        className="w-full px-3 py-2.5 text-sm rounded-xl border border-border bg-background focus:outline-none focus:ring-2 focus:ring-primary"
                      />
                    </div>

                    <div className="space-y-1.5">
                      <label className="text-xs font-semibold text-muted-foreground block">
                        Phone Number (Verified ID)
                      </label>
                      <input
                        type="text"
                        disabled
                        value={customer.phone_e164}
                        className="w-full px-3 py-2.5 text-sm rounded-xl border border-border bg-muted text-muted-foreground cursor-not-allowed"
                      />
                    </div>

                    <div className="space-y-1.5">
                      <label className="text-xs font-semibold text-muted-foreground block">
                        Email Address
                      </label>
                      <input
                        type="email"
                        value={profileForm.email}
                        onChange={(e) =>
                          setProfileForm((p) => ({ ...p, email: e.target.value }))
                        }
                        placeholder="you@example.com"
                        className="w-full px-3 py-2.5 text-sm rounded-xl border border-border bg-background focus:outline-none focus:ring-2 focus:ring-primary"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1.5">
                        <label className="text-xs font-semibold text-muted-foreground block">
                          Gender
                        </label>
                        <select
                          value={profileForm.gender}
                          onChange={(e) =>
                            setProfileForm((p) => ({ ...p, gender: e.target.value }))
                          }
                          className="w-full px-3 py-2.5 text-sm rounded-xl border border-border bg-background focus:outline-none focus:ring-2 focus:ring-primary"
                        >
                          <option value="">Prefer not to say</option>
                          <option value="female">Female</option>
                          <option value="male">Male</option>
                          <option value="non_binary">Non-binary</option>
                        </select>
                      </div>
                      <div className="space-y-1.5">
                        <label className="text-xs font-semibold text-muted-foreground block">
                          Date of Birth
                        </label>
                        <input
                          type="date"
                          value={profileForm.date_of_birth}
                          onChange={(e) =>
                            setProfileForm((p) => ({ ...p, date_of_birth: e.target.value }))
                          }
                          className="w-full px-3 py-2.5 text-sm rounded-xl border border-border bg-background focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                      </div>
                    </div>
                  </div>

                  <div className="space-y-3 pt-2 border-t border-border/70">
                    <label className="flex items-center gap-2.5 text-xs font-semibold cursor-pointer">
                      <input
                        type="checkbox"
                        checked={profileForm.is_sensitive}
                        onChange={(e) =>
                          setProfileForm((p) => ({ ...p, is_sensitive: e.target.checked }))
                        }
                      />
                      <span>I have scalp, skin, or chemical sensitivities</span>
                    </label>
                    <input
                      type="text"
                      value={profileForm.allergies_sensitivities}
                      onChange={(e) =>
                        setProfileForm((p) => ({
                          ...p,
                          allergies_sensitivities: e.target.value,
                        }))
                      }
                      placeholder="Optional note for your stylist (e.g. ammonia-free color, fragrance-free serum)"
                      className="w-full px-3 py-2.5 text-sm rounded-xl border border-border bg-background focus:outline-none focus:ring-2 focus:ring-primary"
                    />
                  </div>

                  <div className="flex flex-col sm:flex-row gap-4 text-xs">
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={profileForm.whatsapp_opt_in}
                        onChange={(e) =>
                          setProfileForm((p) => ({ ...p, whatsapp_opt_in: e.target.checked }))
                        }
                      />
                      <span>Receive appointment reminders on WhatsApp</span>
                    </label>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={profileForm.marketing_opt_in}
                        onChange={(e) =>
                          setProfileForm((p) => ({ ...p, marketing_opt_in: e.target.checked }))
                        }
                      />
                      <span>Receive exclusive member coupons &amp; offers</span>
                    </label>
                  </div>

                  <div className="pt-2">
                    <button
                      type="submit"
                      disabled={savingProfile}
                      className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-primary text-primary-foreground text-sm font-bold shadow-subtle hover:opacity-95 disabled:opacity-50"
                    >
                      {savingProfile && <Loader2 className="w-4 h-4 animate-spin" />}
                      <span>{savingProfile ? "Saving Changes..." : "Save Profile Changes"}</span>
                    </button>
                  </div>
                </form>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}
