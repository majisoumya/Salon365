"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  extractApiError,
  PortalBadge,
  PortalButton,
  PortalCard,
  PortalInput,
} from "@salon360/portal-shared";
import {
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  CreditCard,
  Edit3,
  Scissors,
  Search,
  Sparkles,
  Sun,
  Sunset,
  Moon,
  User,
  UserPlus,
  X,
} from "lucide-react";

export interface WizardCustomer {
  id: string;
  full_name: string;
  phone_e164?: string;
  phone?: string;
  email?: string;
  total_visits?: number;
}

function getCustomerPhone(c: WizardCustomer | null | undefined): string {
  return c?.phone_e164 || c?.phone || "";
}

export interface WizardService {
  service_id?: string;
  id: string;
  service_name?: string;
  name?: string;
  description?: string;
  category_name?: string;
  duration_min?: number;
  base_price?: string | number;
}

export interface WizardStaff {
  id: string;
  display_name: string;
  designation?: string;
  avatar_url?: string | null;
}

export interface WizardBranch {
  id: string;
  name: string;
  code?: string;
  city?: string;
}

interface AvailabilitySlot {
  start_at: string;
  end_at: string;
  local_start_time: string;
  local_end_time: string;
  staff_id: string;
  staff_name: string;
}

interface WalkInBookingWizardProps {
  branches: WizardBranch[];
  activeBranch: WizardBranch | null;
  onSelectBranch: (id: string) => void;
  canWriteCustomers: boolean;
  canRecordPayments: boolean;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
  onBooked: (summary: {
    id: string;
    customerName: string;
    serviceName: string;
    staffName: string;
    startAt: string;
    source: string;
    total: string | number;
    paidNow?: number;
  }) => Promise<void> | void;
  onClose: () => void;
}

const STEPS = [
  { id: 1, label: "Customer" },
  { id: 2, label: "Service" },
  { id: 3, label: "Stylist & Time" },
  { id: 4, label: "Payment" },
  { id: 5, label: "Confirmation" },
] as const;

function localDateISO(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function fmtInr(v: string | number | null | undefined): string {
  const n = Number(v ?? 0);
  if (Number.isNaN(n)) return "₹0.00";
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function WalkInBookingWizard({
  branches,
  activeBranch,
  onSelectBranch,
  canWriteCustomers,
  canRecordPayments,
  apiFetch,
  onBooked,
  onClose,
}: WalkInBookingWizardProps) {
  const branchId = activeBranch?.id || "";

  const [step, setStep] = useState<1 | 2 | 3 | 4 | 5>(1);
  const [mobileSummaryOpen, setMobileSummaryOpen] = useState(false);

  // Step 1: Customer
  const [customers, setCustomers] = useState<WizardCustomer[]>([]);
  const [customerSearch, setCustomerSearch] = useState("");
  const [loadingCustomers, setLoadingCustomers] = useState(false);
  const [selectedCustomer, setSelectedCustomer] = useState<WizardCustomer | null>(null);
  const [showNewCustomer, setShowNewCustomer] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [customerFormErr, setCustomerFormErr] = useState<string | null>(null);
  const [duplicateCustomerId, setDuplicateCustomerId] = useState<string | null>(null);

  // Step 2: Services
  const [services, setServices] = useState<WizardService[]>([]);
  const [loadingServices, setLoadingServices] = useState(false);
  const [serviceSearch, setServiceSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [selectedServiceIds, setSelectedServiceIds] = useState<string[]>([]);

  // Step 3: Stylist & Time
  const [staffList, setStaffList] = useState<WizardStaff[]>([]);
  const [selectedStaffId, setSelectedStaffId] = useState<string>(""); // "" = Any Available
  const [bookingSource, setBookingSource] = useState<"walk_in" | "dashboard">("walk_in");
  const [selectedDate, setSelectedDate] = useState(localDateISO(0));
  const [slots, setSlots] = useState<AvailabilitySlot[]>([]);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState<AvailabilitySlot | null>(null);
  const [bookingNotes, setBookingNotes] = useState("");

  // Step 4: Payment
  const [quoteData, setQuoteData] = useState<{
    subtotal?: string | number;
    discount_total?: string | number;
    tax_total?: string | number;
    grand_total?: string | number;
    advance_required?: string | number;
  } | null>(null);
  const [collectNow, setCollectNow] = useState(false);
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState<"cash" | "upi" | "card" | "pos">("cash");

  // Submission & Feedback
  const [isSaving, setIsSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmedId, setConfirmedId] = useState<string | null>(null);

  // Load customers
  const loadCustomers = useCallback(async () => {
    setLoadingCustomers(true);
    try {
      const qs = customerSearch.trim()
        ? `/customers?limit=40&search=${encodeURIComponent(customerSearch.trim())}`
        : "/customers?limit=40";
      const res = await apiFetch(qs);
      if (res.ok) {
        setCustomers(await res.json());
      }
    } finally {
      setLoadingCustomers(false);
    }
  }, [customerSearch, apiFetch]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  // Load branch services & staff
  const loadBranchCatalog = useCallback(async () => {
    if (!branchId) return;
    setLoadingServices(true);
    try {
      const [catRes, stRes] = await Promise.all([
        apiFetch(`/public/branches/${branchId}/catalog`),
        apiFetch(`/staff?branch_id=${branchId}&bookable_only=true`),
      ]);
      if (catRes.ok) {
        const catData = await catRes.json();
        const rawServices: WizardService[] = Array.isArray(catData)
          ? catData
          : Array.isArray(catData?.services)
            ? catData.services
            : Array.isArray(catData?.categories)
              ? catData.categories.flatMap((c: any) => c.services || [])
              : [];
        setServices(rawServices);
      }
      if (stRes.ok) {
        setStaffList(await stRes.json());
      }
    } finally {
      setLoadingServices(false);
    }
  }, [branchId, apiFetch]);

  useEffect(() => {
    loadBranchCatalog();
  }, [loadBranchCatalog]);

  const categories = useMemo(() => {
    const set = new Set<string>();
    services.forEach((s) => {
      if (s.category_name) set.add(s.category_name);
    });
    return ["all", ...Array.from(set)];
  }, [services]);

  const filteredServices = useMemo(() => {
    return services.filter((s) => {
      if (selectedCategory !== "all" && s.category_name !== selectedCategory) return false;
      if (serviceSearch.trim()) {
        const q = serviceSearch.toLowerCase();
        const name = (s.service_name || s.name || "").toLowerCase();
        const desc = (s.description || "").toLowerCase();
        if (!name.includes(q) && !desc.includes(q)) return false;
      }
      return true;
    });
  }, [services, selectedCategory, serviceSearch]);

  const selectedServices = useMemo(
    () => services.filter((s) => selectedServiceIds.includes(s.service_id || s.id)),
    [services, selectedServiceIds]
  );

  const combinedDuration = useMemo(
    () => selectedServices.reduce((sum, s) => sum + Number(s.duration_min || 30), 0),
    [selectedServices]
  );

  const subtotalAmount = useMemo(
    () => selectedServices.reduce((sum, s) => sum + Number(s.base_price || 0), 0),
    [selectedServices]
  );

  const primaryServiceId = selectedServiceIds[0] || "";

  // Fetch live availability whenever in Step 3 and inputs change
  const fetchAvailability = useCallback(async () => {
    if (!branchId || !primaryServiceId || !selectedDate) return;
    setLoadingSlots(true);
    setSelectedSlot(null);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams({
        branch_id: branchId,
        service_id: primaryServiceId,
        date: selectedDate,
      });
      if (selectedStaffId) params.set("staff_id", selectedStaffId);
      if (bookingSource === "walk_in") params.set("min_notice_minutes", "0");
      const res = await apiFetch(`/availability?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setSlots(data?.slots || data?.available_slots || []);
      } else {
        setSlots([]);
        setErrorMsg(await extractApiError(res, "Unable to fetch availability."));
      }
    } finally {
      setLoadingSlots(false);
    }
  }, [branchId, primaryServiceId, selectedDate, selectedStaffId, bookingSource, apiFetch]);

  useEffect(() => {
    if (step === 3 && primaryServiceId && selectedDate) {
      fetchAvailability();
    }
  }, [step, primaryServiceId, selectedDate, selectedStaffId, bookingSource, fetchAvailability]);

  // Group slots into Morning / Afternoon / Evening
  const groupedSlots = useMemo(() => {
    const morning: AvailabilitySlot[] = [];
    const afternoon: AvailabilitySlot[] = [];
    const evening: AvailabilitySlot[] = [];
    slots.forEach((sl) => {
      const hr = new Date(sl.start_at).getHours();
      if (hr < 12) morning.push(sl);
      else if (hr < 17) afternoon.push(sl);
      else evening.push(sl);
    });
    return { morning, afternoon, evening };
  }, [slots]);

  // Fetch pricing quote when entering Step 4
  useEffect(() => {
    if (step !== 4 || !branchId || selectedServices.length === 0 || !selectedSlot) return;
    let active = true;
    (async () => {
      try {
        let cursor = new Date(selectedSlot.start_at);
        const quoteServices = selectedServices.map((svc) => {
          const lineStart = cursor.toISOString();
          const dur = Number(svc.duration_min || 30);
          cursor = new Date(cursor.getTime() + dur * 60_000);
          return {
            service_id: svc.service_id || svc.id,
            staff_id: selectedSlot.staff_id,
            starts_at: lineStart,
          };
        });
        const res = await apiFetch("/pricing/quote", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            branch_id: branchId,
            customer_id: selectedCustomer?.id,
            services: quoteServices,
          }),
        });
        if (active && res.ok) {
          const q = await res.json();
          setQuoteData(q);
          if (!payAmount && q?.grand_total) {
            setPayAmount(String(q.grand_total));
          }
        }
      } catch {
        // Fallback to subtotalAmount gracefully
      }
    })();
    return () => {
      active = false;
    };
  }, [step, branchId, selectedCustomer?.id, selectedServices, selectedSlot, apiFetch, payAmount]);

  const grandTotal = Number(quoteData?.grand_total ?? subtotalAmount);
  const depositAmount = Number(quoteData?.advance_required ?? 0);
  const paidNowAmount = collectNow && canRecordPayments ? Number(payAmount || 0) : 0;
  const remainingBalance = Math.max(0, grandTotal - paidNowAmount);

  const expectedEndTime = useMemo(() => {
    if (!selectedSlot) return null;
    const end = new Date(selectedSlot.start_at);
    end.setMinutes(end.getMinutes() + (combinedDuration || 30));
    return end;
  }, [selectedSlot, combinedDuration]);

  const toggleService = (id: string) => {
    setSelectedServiceIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleSelectExistingDuplicate = async () => {
    if (!duplicateCustomerId) return;
    setIsSaving(true);
    try {
      const res = await apiFetch(`/customers/${duplicateCustomerId}`);
      if (res.ok) {
        const existing: WizardCustomer = await res.json();
        setCustomers((prev) => [existing, ...prev.filter((c) => c.id !== existing.id)]);
        setSelectedCustomer(existing);
        setShowNewCustomer(false);
        setDuplicateCustomerId(null);
        setCustomerFormErr(null);
        setStep(2);
      } else {
        setCustomerFormErr("Unable to load existing customer record.");
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleRegisterCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    setCustomerFormErr(null);
    setDuplicateCustomerId(null);
    if (!newName.trim() || newName.trim().length < 2) {
      setCustomerFormErr("Customer name is required (min 2 characters).");
      return;
    }
    const cleanedPhone = newPhone.trim();
    if (!cleanedPhone || cleanedPhone.replace(/[\s\-\(\)\.]/g, "").length < 8) {
      setCustomerFormErr("Please enter a valid phone number.");
      return;
    }
    setIsSaving(true);
    try {
      const res = await apiFetch("/customers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: newName.trim(),
          phone_e164: cleanedPhone,
          email: newEmail.trim() || undefined,
          source: "walk_in",
          preferred_branch_id: branchId || undefined,
        }),
      });
      if (res.ok) {
        const created: WizardCustomer = await res.json();
        setCustomers((prev) => [created, ...prev.filter((c) => c.id !== created.id)]);
        setSelectedCustomer(created);
        setShowNewCustomer(false);
        setNewName("");
        setNewPhone("");
        setNewEmail("");
        setStep(2);
      } else if (res.status === 409) {
        const cloned = res.clone();
        const errBody = await cloned.json().catch(() => null);
        const dupId = errBody?.error?.details?.existing_customer_id || null;
        setDuplicateCustomerId(dupId);
        const msg = await extractApiError(res, "This customer may already be registered.");
        setCustomerFormErr(msg);
      } else {
        const msg = await extractApiError(res, "Unable to create customer. Please try again.");
        setCustomerFormErr(msg);
      }
    } catch {
      setCustomerFormErr("Unable to create customer. Please check your connection and try again.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleConfirmBooking = async () => {
    if (!branchId || !selectedCustomer || selectedServices.length === 0 || !selectedSlot) return;
    setIsSaving(true);
    setErrorMsg(null);
    try {
      let cursor = new Date(selectedSlot.start_at);
      const serviceLines = selectedServices.map((svc) => {
        const lineStart = cursor.toISOString();
        const dur = Number(svc.duration_min || 30);
        cursor = new Date(cursor.getTime() + dur * 60_000);
        return {
          service_id: svc.service_id || svc.id,
          staff_id: selectedSlot.staff_id,
          starts_at: lineStart,
        };
      });

      const idempKey = `rec-${branchId.slice(0, 8)}-${selectedCustomer.id.slice(0, 8)}-${selectedSlot.staff_id.slice(0, 8)}-${selectedSlot.start_at}`;
      const res = await apiFetch("/appointments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: branchId,
          customer_id: selectedCustomer.id,
          services: serviceLines,
          source: bookingSource,
          notes:
            bookingNotes.trim() ||
            (bookingSource === "walk_in" ? "Walk-in reception booking" : "Manual reception booking"),
          idempotency_key: idempKey,
          override_notice_restrictions: bookingSource === "walk_in",
        }),
      });

      if (!res.ok) {
        setErrorMsg(
          await extractApiError(
            res,
            "Unable to create appointment. Please review the details and try again."
          )
        );
        return;
      }

      const created = await res.json();
      let recordedPaid = 0;

      if (collectNow && canRecordPayments && paidNowAmount > 0) {
        const payRes = await apiFetch("/payments/record-offline", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": `rec-pay-${created.id}`,
          },
          body: JSON.stringify({
            appointment_id: created.id,
            amount: paidNowAmount,
            method: payMethod,
            notes: `Counter collection during ${bookingSource === "walk_in" ? "walk-in" : "manual"} booking`,
          }),
        });
        if (payRes.ok) recordedPaid = paidNowAmount;
      }

      setConfirmedId(created.id);
      await onBooked({
        id: created.id,
        customerName: selectedCustomer.full_name,
        serviceName: selectedServices.map((s) => s.service_name || s.name).join(", "),
        staffName: selectedSlot.staff_name,
        startAt: selectedSlot.start_at,
        source: bookingSource,
        total: created.grand_total ?? grandTotal,
        paidNow: recordedPaid || undefined,
      });
    } finally {
      setIsSaving(false);
    }
  };

  const canProceedStep =
    (step === 1 && Boolean(selectedCustomer)) ||
    (step === 2 && selectedServiceIds.length > 0) ||
    (step === 3 && Boolean(selectedSlot)) ||
    step === 4;

  const SummaryContent = (
    <div className="space-y-3 text-xs">
      <div className="flex items-center justify-between border-b border-border pb-2.5">
        <span className="font-bold text-foreground uppercase tracking-wider text-[11px]">
          Booking Summary
        </span>
        <PortalBadge variant="primary">
          {bookingSource === "walk_in" ? "Walk-in" : "Manual"}
        </PortalBadge>
      </div>

      <div className="space-y-2.5">
        <div>
          <p className="text-[11px] text-muted-foreground">Customer</p>
          <p className="font-semibold text-foreground">
            {selectedCustomer ? `${selectedCustomer.full_name} (${getCustomerPhone(selectedCustomer)})` : "Not selected"}
          </p>
        </div>
        <div>
          <p className="text-[11px] text-muted-foreground">Branch</p>
          <p className="font-semibold text-foreground">{activeBranch?.name || "Branch"}</p>
        </div>
        <div>
          <p className="text-[11px] text-muted-foreground">
            Services ({selectedServices.length}) · {combinedDuration} mins
          </p>
          {selectedServices.length === 0 ? (
            <p className="text-muted-foreground italic">No service selected</p>
          ) : (
            <ul className="space-y-0.5 mt-0.5">
              {selectedServices.map((s) => (
                <li key={s.service_id || s.id} className="flex justify-between font-medium text-foreground">
                  <span className="truncate pr-2">{s.service_name || s.name}</span>
                  <span>{fmtInr(s.base_price)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <p className="text-[11px] text-muted-foreground">Stylist &amp; Slot</p>
          <p className="font-semibold text-foreground">
            {selectedSlot
              ? `${selectedSlot.staff_name} · ${selectedDate} at ${selectedSlot.local_start_time}`
              : selectedStaffId
                ? staffList.find((x) => x.id === selectedStaffId)?.display_name || "Selected Stylist"
                : "Any Available Stylist"}
          </p>
        </div>
      </div>

      <div className="border-t border-border pt-3 space-y-1">
        <div className="flex justify-between text-muted-foreground">
          <span>Total Amount</span>
          <span className="font-bold text-foreground text-sm">{fmtInr(grandTotal)}</span>
        </div>
        {paidNowAmount > 0 && (
          <div className="flex justify-between text-emerald-600 dark:text-emerald-400">
            <span>Paying Now ({payMethod.toUpperCase()})</span>
            <span className="font-semibold">-{fmtInr(paidNowAmount)}</span>
          </div>
        )}
        <div className="flex justify-between text-muted-foreground">
          <span>Balance Due</span>
          <span className="font-semibold text-foreground">{fmtInr(remainingBalance)}</span>
        </div>
      </div>
    </div>
  );

  return (
    <PortalCard className="p-5 sm:p-6 space-y-6 border-primary/25 shadow-card motion-reduce:transition-none">
      {/* Top Header & Progress Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-primary" />
            <h2 className="text-base font-bold text-foreground">
              Walk-in &amp; Manual Appointment Booking
            </h2>
          </div>
          <p className="text-xs text-muted-foreground">
            Complete the 5 guided steps to reserve a real-time slot and notify the stylist.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="self-start sm:self-auto p-1.5 rounded-xl border border-border text-muted-foreground hover:text-foreground hover:bg-muted cursor-pointer"
          aria-label="Close booking wizard"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* 5-Step Progress Indicator */}
      <nav aria-label="Booking progress" className="grid grid-cols-5 gap-1.5 sm:gap-2">
        {STEPS.map((s) => {
          const isCompleted = step > s.id || Boolean(confirmedId);
          const isCurrent = step === s.id && !confirmedId;
          const canJump = s.id < step && !confirmedId;
          return (
            <button
              key={s.id}
              type="button"
              disabled={!canJump}
              onClick={() => canJump && setStep(s.id as 1 | 2 | 3 | 4 | 5)}
              className={`flex flex-col sm:flex-row items-center justify-center gap-1.5 px-2 py-2 rounded-xl border text-[11px] font-semibold transition-all motion-reduce:transition-none ${
                isCurrent
                  ? "border-primary bg-primary/10 text-primary shadow-subtle"
                  : isCompleted
                    ? "border-emerald-300 bg-emerald-50/70 text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-300 dark:border-emerald-700/50 cursor-pointer"
                    : "border-border bg-muted/40 text-muted-foreground"
              }`}
            >
              <span
                className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold shrink-0 ${
                  isCurrent
                    ? "bg-primary text-primary-foreground"
                    : isCompleted
                      ? "bg-emerald-600 text-white"
                      : "bg-muted text-muted-foreground"
                }`}
              >
                {isCompleted ? <Check className="w-3 h-3" /> : s.id}
              </span>
              <span className="truncate hidden sm:inline">{s.label}</span>
            </button>
          );
        })}
      </nav>

      {/* Mobile Collapsible Summary */}
      <div className="lg:hidden">
        <button
          type="button"
          onClick={() => setMobileSummaryOpen((p) => !p)}
          className="w-full flex items-center justify-between px-4 py-2.5 rounded-xl border border-border bg-muted/40 text-xs font-semibold text-foreground cursor-pointer"
        >
          <span>
            Summary · {selectedServices.length} service(s) · {fmtInr(grandTotal)}
          </span>
          {mobileSummaryOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
        {mobileSummaryOpen && <div className="mt-2 p-4 rounded-xl border border-border bg-card">{SummaryContent}</div>}
      </div>

      {errorMsg && (
        <div className="p-3.5 rounded-xl border border-rose-200 bg-rose-50 text-xs font-medium text-rose-800">
          {errorMsg}
        </div>
      )}

      {/* Main 2-Column Layout (Wizard + Sticky Summary) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        <div className="lg:col-span-2 space-y-5">
          {/* STEP 1: CUSTOMER */}
          {step === 1 && (
            <div className="space-y-4">
              <div className="flex flex-col sm:flex-row gap-2.5 sm:items-end">
                <div className="flex-1 space-y-1">
                  <label className="text-xs font-semibold text-foreground">
                    Search Customer <span className="text-rose-500">*</span>
                  </label>
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
                    <PortalInput
                      value={customerSearch}
                      onChange={(e) => setCustomerSearch(e.target.value)}
                      placeholder="Search by customer name or phone number..."
                      className="pl-8 py-2 text-xs"
                    />
                  </div>
                </div>
                {canWriteCustomers && (
                  <PortalButton
                    variant="outline"
                    onClick={() => {
                      setShowNewCustomer((p) => !p);
                      setCustomerFormErr(null);
                    }}
                  >
                    <UserPlus className="w-3.5 h-3.5" />
                    {showNewCustomer ? "Back to Search" : "+ Add New Customer"}
                  </PortalButton>
                )}
              </div>

              {showNewCustomer && canWriteCustomers ? (
                <form
                  onSubmit={handleRegisterCustomer}
                  className="p-4 rounded-xl border border-border bg-muted/30 space-y-3"
                >
                  <h3 className="text-xs font-bold text-foreground">Register Walk-in Customer</h3>
                  {customerFormErr && (
                    <div className="p-2.5 rounded-lg border border-rose-200 bg-rose-50 text-xs font-medium text-rose-700 flex flex-wrap items-center justify-between gap-2">
                      <span>{customerFormErr}</span>
                      {duplicateCustomerId && (
                        <PortalButton variant="outline" onClick={handleSelectExistingDuplicate}>
                          Select Existing Customer
                        </PortalButton>
                      )}
                    </div>
                  )}
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">
                        Full Name <span className="text-rose-500">*</span>
                      </label>
                      <PortalInput
                        required
                        value={newName}
                        onChange={(e) => setNewName(e.target.value)}
                        placeholder="e.g. Rahul Sharma"
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">
                        Phone Number <span className="text-rose-500">*</span>
                      </label>
                      <PortalInput
                        required
                        value={newPhone}
                        onChange={(e) => setNewPhone(e.target.value)}
                        placeholder="+919876543210"
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-semibold text-foreground">Email (optional)</label>
                      <PortalInput
                        type="email"
                        value={newEmail}
                        onChange={(e) => setNewEmail(e.target.value)}
                        placeholder="guest@example.com"
                      />
                    </div>
                  </div>
                  <div className="flex justify-end gap-2">
                    <PortalButton variant="outline" onClick={() => setShowNewCustomer(false)}>
                      Cancel
                    </PortalButton>
                    <PortalButton type="submit" disabled={isSaving}>
                      {isSaving ? "Registering..." : "Save & Select Customer"}
                    </PortalButton>
                  </div>
                </form>
              ) : (
                <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                  {loadingCustomers ? (
                    <div className="p-6 text-center text-xs text-muted-foreground animate-pulse">
                      Searching customers...
                    </div>
                  ) : customers.length === 0 ? (
                    <div className="p-6 rounded-xl border border-dashed border-border text-center text-xs text-muted-foreground">
                      No customers found. Add a new customer to continue.
                    </div>
                  ) : (
                    customers.map((c) => {
                      const isSel = selectedCustomer?.id === c.id;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => setSelectedCustomer(c)}
                          className={`w-full text-left p-3 rounded-xl border text-xs flex items-center justify-between transition-all cursor-pointer motion-reduce:transition-none ${
                            isSel
                              ? "bg-primary/10 border-primary shadow-subtle"
                              : "bg-card border-border hover:border-primary/40 hover:bg-muted/40"
                          }`}
                        >
                          <div className="flex items-center gap-2.5">
                            <div className="w-8 h-8 rounded-full bg-primary/10 text-primary flex items-center justify-center font-bold">
                              <User className="w-4 h-4" />
                            </div>
                            <div>
                              <p className="font-bold text-foreground">{c.full_name}</p>
                              <p className="text-[11px] text-muted-foreground">
                                {getCustomerPhone(c)}
                                {c.total_visits !== undefined ? ` · ${c.total_visits} visits` : ""}
                              </p>
                            </div>
                          </div>
                          {isSel && <PortalBadge variant="success">Selected</PortalBadge>}
                        </button>
                      );
                    })
                  )}
                </div>
              )}

              {selectedCustomer && (
                <div className="flex items-center justify-between p-3 rounded-xl border border-emerald-200 bg-emerald-50/50 dark:bg-emerald-950/20 text-xs">
                  <span>
                    Selected: <strong className="text-foreground">{selectedCustomer.full_name}</strong> (
                    {getCustomerPhone(selectedCustomer)})
                  </span>
                  <button
                    type="button"
                    onClick={() => setSelectedCustomer(null)}
                    className="text-rose-600 font-semibold hover:underline cursor-pointer"
                  >
                    Clear
                  </button>
                </div>
              )}
            </div>
          )}

          {/* STEP 2: SERVICE SELECTION */}
          {step === 2 && (
            <div className="space-y-4">
              {branches.length > 1 && (
                <div className="space-y-1">
                  <label className="text-xs font-semibold text-foreground">Branch</label>
                  <select
                    value={branchId}
                    onChange={(e) => {
                      onSelectBranch(e.target.value);
                      setSelectedServiceIds([]);
                      setSelectedSlot(null);
                    }}
                    className="w-full rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground"
                  >
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name} {b.city ? `(${b.city})` : ""}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="flex flex-col sm:flex-row sm:items-center gap-2.5">
                <div className="relative min-w-[240px] sm:w-72 shrink-0">
                  <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-muted-foreground" />
                  <PortalInput
                    value={serviceSearch}
                    onChange={(e) => setServiceSearch(e.target.value)}
                    placeholder="Filter services by name or description..."
                    className="pl-8 py-2 text-xs"
                  />
                </div>
                <div className="flex gap-1.5 overflow-x-auto pb-1 min-w-0 flex-1">
                  {categories.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setSelectedCategory(cat)}
                      className={`px-3 py-1.5 rounded-xl text-xs font-semibold whitespace-nowrap border cursor-pointer ${
                        selectedCategory === cat
                          ? "bg-primary text-primary-foreground border-primary"
                          : "bg-card text-muted-foreground border-border hover:text-foreground"
                      }`}
                    >
                      {cat === "all" ? "All Categories" : cat}
                    </button>
                  ))}
                </div>
              </div>

              {loadingServices ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {[1, 2, 3, 4].map((n) => (
                    <div key={n} className="h-24 rounded-xl border border-border bg-muted/50 animate-pulse" />
                  ))}
                </div>
              ) : filteredServices.length === 0 ? (
                <div className="p-6 text-center text-xs text-muted-foreground border border-dashed border-border rounded-xl">
                  No matching services configured for {activeBranch?.name}.
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-h-80 overflow-y-auto pr-1">
                  {filteredServices.map((s) => {
                    const sid = s.service_id || s.id;
                    const isPicked = selectedServiceIds.includes(sid);
                    return (
                      <button
                        key={sid}
                        type="button"
                        onClick={() => toggleService(sid)}
                        className={`text-left p-3.5 rounded-xl border transition-all space-y-1.5 cursor-pointer motion-reduce:transition-none ${
                          isPicked
                            ? "bg-primary/10 border-primary shadow-subtle"
                            : "bg-card border-border hover:border-primary/40 hover:-translate-y-0.5"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-bold text-xs text-foreground flex items-center gap-1.5">
                            <Scissors className="w-3.5 h-3.5 text-primary shrink-0" />
                            {s.service_name || s.name}
                          </span>
                          <span className="font-bold text-xs text-foreground shrink-0">
                            {fmtInr(s.base_price)}
                          </span>
                        </div>
                        {s.description && (
                          <p className="text-[11px] text-muted-foreground line-clamp-2">{s.description}</p>
                        )}
                        <div className="flex items-center justify-between pt-1">
                          <span className="text-[11px] text-muted-foreground flex items-center gap-1">
                            <Clock className="w-3 h-3" /> {s.duration_min || 30} mins
                          </span>
                          {s.category_name && <PortalBadge variant="neutral">{s.category_name}</PortalBadge>}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* STEP 3: STYLIST & TIME */}
          {step === 3 && (
            <div className="space-y-5">
              {/* Booking Type */}
              <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-muted/30">
                <div>
                  <p className="text-xs font-bold text-foreground">Booking Source</p>
                  <p className="text-[11px] text-muted-foreground">
                    Walk-in allows immediate short-notice slots at the salon counter.
                  </p>
                </div>
                <div className="inline-flex rounded-xl border border-border p-0.5 bg-card">
                  <button
                    type="button"
                    onClick={() => setBookingSource("walk_in")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                      bookingSource === "walk_in"
                        ? "bg-primary text-primary-foreground shadow-sm"
                        : "text-muted-foreground"
                    }`}
                  >
                    Walk-in
                  </button>
                  <button
                    type="button"
                    onClick={() => setBookingSource("dashboard")}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                      bookingSource === "dashboard"
                        ? "bg-primary text-primary-foreground shadow-sm"
                        : "text-muted-foreground"
                    }`}
                  >
                    Manual / Phone
                  </button>
                </div>
              </div>

              {/* Stylist Cards */}
              <div className="space-y-2">
                <label className="text-xs font-semibold text-foreground">Select Stylist</label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <button
                    type="button"
                    onClick={() => setSelectedStaffId("")}
                    className={`p-3 rounded-xl border text-left text-xs transition-all cursor-pointer ${
                      selectedStaffId === ""
                        ? "bg-primary/10 border-primary shadow-subtle"
                        : "bg-card border-border hover:border-primary/40"
                    }`}
                  >
                    <p className="font-bold text-foreground">Any Available Stylist</p>
                    <p className="text-[11px] text-muted-foreground">Fastest next opening</p>
                  </button>
                  {staffList.map((st) => {
                    const isSel = selectedStaffId === st.id;
                    const initials = st.display_name
                      .split(" ")
                      .map((n) => n[0])
                      .join("")
                      .slice(0, 2)
                      .toUpperCase();
                    return (
                      <button
                        key={st.id}
                        type="button"
                        onClick={() => setSelectedStaffId(st.id)}
                        className={`p-3 rounded-xl border text-left text-xs flex items-center gap-2.5 transition-all cursor-pointer ${
                          isSel
                            ? "bg-primary/10 border-primary shadow-subtle"
                            : "bg-card border-border hover:border-primary/40"
                        }`}
                      >
                        <div className="w-8 h-8 rounded-full bg-primary/15 text-primary font-bold flex items-center justify-center shrink-0">
                          {initials}
                        </div>
                        <div className="min-w-0">
                          <p className="font-bold text-foreground truncate">{st.display_name}</p>
                          <p className="text-[11px] text-muted-foreground truncate">
                            {st.designation || "Stylist"}
                          </p>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Date Picker + Shortcuts */}
              <div className="flex flex-wrap items-end gap-3">
                <div className="space-y-1">
                  <label className="block text-xs font-semibold text-foreground">Appointment Date</label>
                  <PortalInput
                    type="date"
                    min={localDateISO(0)}
                    value={selectedDate}
                    onChange={(e) => setSelectedDate(e.target.value)}
                    className="w-44 py-2 text-xs"
                  />
                </div>
                <PortalButton
                  variant={selectedDate === localDateISO(0) ? "primary" : "outline"}
                  onClick={() => setSelectedDate(localDateISO(0))}
                >
                  Today
                </PortalButton>
                <PortalButton
                  variant={selectedDate === localDateISO(1) ? "primary" : "outline"}
                  onClick={() => setSelectedDate(localDateISO(1))}
                >
                  Tomorrow
                </PortalButton>
              </div>

              {/* Grouped Time Slots */}
              <div className="space-y-3">
                <label className="text-xs font-semibold text-foreground">Available Time Slots</label>
                {loadingSlots ? (
                  <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                    {[1, 2, 3, 4, 5, 6].map((n) => (
                      <div key={n} className="h-9 rounded-xl bg-muted animate-pulse" />
                    ))}
                  </div>
                ) : slots.length === 0 ? (
                  <div className="p-5 rounded-xl border border-dashed border-border text-center text-xs text-muted-foreground">
                    No available time slots for this stylist on the selected date.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {(
                      [
                        { title: "Morning", icon: Sun, items: groupedSlots.morning },
                        { title: "Afternoon", icon: Sunset, items: groupedSlots.afternoon },
                        { title: "Evening", icon: Moon, items: groupedSlots.evening },
                      ] as const
                    ).map(
                      (grp) =>
                        grp.items.length > 0 && (
                          <div key={grp.title} className="space-y-1.5">
                            <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                              <grp.icon className="w-3.5 h-3.5 text-primary" /> {grp.title}
                            </p>
                            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2">
                              {grp.items.map((sl, idx) => {
                                const isPicked =
                                  selectedSlot?.start_at === sl.start_at &&
                                  selectedSlot?.staff_id === sl.staff_id;
                                return (
                                  <button
                                    key={`${sl.staff_id}-${sl.start_at}-${idx}`}
                                    type="button"
                                    onClick={() => setSelectedSlot(sl)}
                                    className={`px-3 py-2.5 rounded-xl border text-center transition-all cursor-pointer motion-reduce:transition-none ${
                                      isPicked
                                        ? "bg-primary text-primary-foreground border-primary shadow-sm"
                                        : "bg-card text-foreground border-border hover:border-primary/40 hover:bg-muted/40"
                                    }`}
                                  >
                                    <span className="text-xs font-bold block">{sl.local_start_time}</span>
                                    <span
                                      className={`text-[10px] block truncate mt-0.5 ${
                                        isPicked ? "text-primary-foreground/85" : "text-muted-foreground"
                                      }`}
                                    >
                                      {sl.staff_name}
                                    </span>
                                  </button>
                                );
                              })}
                            </div>
                          </div>
                        )
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* STEP 4: PAYMENT */}
          {step === 4 && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl border border-border bg-muted/30 space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Service Subtotal</span>
                  <span className="font-semibold text-foreground">
                    {fmtInr(quoteData?.subtotal ?? subtotalAmount)}
                  </span>
                </div>
                {Number(quoteData?.discount_total || 0) > 0 && (
                  <div className="flex justify-between text-emerald-600">
                    <span>Applied Discount</span>
                    <span>-{fmtInr(quoteData?.discount_total)}</span>
                  </div>
                )}
                {Number(quoteData?.tax_total || 0) > 0 && (
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Tax</span>
                    <span className="text-foreground">{fmtInr(quoteData?.tax_total)}</span>
                  </div>
                )}
                {depositAmount > 0 && (
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Policy Deposit</span>
                    <span className="text-foreground">{fmtInr(depositAmount)}</span>
                  </div>
                )}
                <div className="flex justify-between border-t border-border pt-2 font-bold text-sm">
                  <span className="text-foreground">Grand Total</span>
                  <span className="text-foreground">{fmtInr(grandTotal)}</span>
                </div>
              </div>

              {canRecordPayments ? (
                <div className="p-4 rounded-xl border border-border bg-card space-y-3">
                  <label className="flex items-center gap-2 text-xs font-semibold text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={collectNow}
                      onChange={(e) => {
                        setCollectNow(e.target.checked);
                        if (e.target.checked && !payAmount) setPayAmount(String(grandTotal));
                      }}
                    />
                    <CreditCard className="w-4 h-4 text-primary" />
                    Collect Payment at Counter Now (optional)
                  </label>

                  {collectNow && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                      <div className="space-y-1">
                        <label className="text-xs font-semibold text-foreground">Amount Paid (₹)</label>
                        <PortalInput
                          type="number"
                          min="1"
                          max={grandTotal}
                          step="0.01"
                          value={payAmount}
                          onChange={(e) => setPayAmount(e.target.value)}
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-semibold text-foreground">Payment Method</label>
                        <select
                          value={payMethod}
                          onChange={(e) => setPayMethod(e.target.value as any)}
                          className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-xs text-foreground"
                        >
                          <option value="cash">Cash</option>
                          <option value="upi">UPI</option>
                          <option value="card">Card</option>
                          <option value="pos">POS Terminal</option>
                        </select>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">
                  Payment collection will be settled at checkout (requires <code>payments.record</code>).
                </p>
              )}

              <div className="space-y-1">
                <label className="text-xs font-semibold text-foreground">Booking Notes (optional)</label>
                <PortalInput
                  value={bookingNotes}
                  onChange={(e) => setBookingNotes(e.target.value)}
                  placeholder="Special requests, hair preferences, or walk-in remarks..."
                />
              </div>
            </div>
          )}

          {/* STEP 5: REVIEW & CONFIRMATION */}
          {step === 5 && (
            <div className="space-y-4">
              {confirmedId ? (
                <div className="p-6 rounded-2xl border border-emerald-300 bg-emerald-50/50 dark:bg-emerald-950/20 text-center space-y-3">
                  <CheckCircle2 className="w-10 h-10 text-emerald-600 mx-auto" />
                  <h3 className="text-base font-bold text-foreground">
                    Appointment successfully created.
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Reference ID: <span className="font-mono font-bold text-foreground">{confirmedId}</span> ·
                    Assigned Stylist: <span className="font-semibold text-foreground">{selectedSlot?.staff_name}</span>
                  </p>
                  <div className="pt-2">
                    <PortalButton onClick={onClose}>Done &amp; Return to Schedule</PortalButton>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <PortalBadge variant="primary">
                      {bookingSource === "walk_in" ? "WALK-IN / RECEPTIONIST MANUAL" : "RECEPTIONIST MANUAL"}
                    </PortalBadge>
                    <button
                      type="button"
                      onClick={() => setStep(1)}
                      className="text-xs font-semibold text-primary hover:underline flex items-center gap-1 cursor-pointer"
                    >
                      <Edit3 className="w-3.5 h-3.5" /> Edit Booking Details
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                    <div className="p-4 rounded-xl border border-border bg-muted/30 space-y-1">
                      <p className="text-[11px] font-bold uppercase text-muted-foreground">Customer</p>
                      <p className="font-bold text-foreground">{selectedCustomer?.full_name}</p>
                      <p className="text-muted-foreground">{getCustomerPhone(selectedCustomer)}</p>
                    </div>
                    <div className="p-4 rounded-xl border border-border bg-muted/30 space-y-1">
                      <p className="text-[11px] font-bold uppercase text-muted-foreground">Appointment</p>
                      <p className="font-bold text-foreground">
                        {selectedServices.map((s) => s.service_name || s.name).join(", ")}
                      </p>
                      <p className="text-muted-foreground">
                        {selectedSlot?.staff_name} · {activeBranch?.name}
                      </p>
                      <p className="text-muted-foreground">
                        {selectedDate} · {selectedSlot?.local_start_time || ""} –{" "}
                        {selectedSlot?.local_end_time ||
                          (expectedEndTime
                            ? expectedEndTime.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
                            : "")}
                      </p>
                    </div>
                    <div className="p-4 rounded-xl border border-border bg-muted/30 space-y-1">
                      <p className="text-[11px] font-bold uppercase text-muted-foreground">Payment</p>
                      <p className="font-bold text-foreground">Total: {fmtInr(grandTotal)}</p>
                      <p className="text-muted-foreground">Paid Now: {fmtInr(paidNowAmount)}</p>
                      <p className="text-muted-foreground">Balance Due: {fmtInr(remainingBalance)}</p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Footer Navigation Controls */}
          {!confirmedId && (
            <div className="flex items-center justify-between pt-4 border-t border-border">
              <PortalButton
                variant="outline"
                onClick={() => (step > 1 ? setStep((s) => (s - 1) as 1 | 2 | 3 | 4 | 5) : onClose())}
                disabled={isSaving}
              >
                {step === 1 ? "Cancel" : "Back"}
              </PortalButton>

              {step < 5 ? (
                <PortalButton
                  disabled={!canProceedStep}
                  onClick={() => setStep((s) => (s + 1) as 1 | 2 | 3 | 4 | 5)}
                >
                  Continue
                </PortalButton>
              ) : (
                <PortalButton disabled={isSaving} onClick={handleConfirmBooking}>
                  <Calendar className="w-3.5 h-3.5" />
                  {isSaving ? "Creating your appointment..." : "Confirm Appointment"}
                </PortalButton>
              )}
            </div>
          )}
        </div>

        {/* Sticky Desktop Booking Summary Sidebar */}
        <aside className="hidden lg:block sticky top-6 p-5 rounded-2xl border border-border bg-muted/25">
          {SummaryContent}
        </aside>
      </div>
    </PortalCard>
  );
}
