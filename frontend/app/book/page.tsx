"use client";

import React, { useEffect, useState, useMemo, useCallback, useRef } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  Calendar,
  Clock,
  Scissors,
  Sparkles,
  User,
  Phone,
  Mail,
  CheckCircle2,
  AlertTriangle,
  ArrowRight,
  ArrowLeft,
  Building2,
  ShieldCheck,
  Heart,
  ChevronRight,
  RefreshCw,
  Download,
  MessageCircle,
  MapPin,
  Check,
  Copy,
  Info,
  Tag,
  Wallet,
} from "lucide-react";
import { CustomerCoupon, useCustomerAuth } from "@/lib/customer-auth-context";
import {
  fetchPublicBranchesCached,
  fetchPublicCatalogCached,
  fetchPublicStaffCached,
} from "@/lib/public-data-cache";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog } from "@/components/ui/dialog";

// ============================================================================
// TYPES
// ============================================================================

interface BranchOption {
  id: string;
  name: string;
  code: string;
  address: string;
  city: string;
  phone: string;
  timezone: string;
  public_slug?: string;
}

interface ServiceItem {
  id: string;
  name: string;
  description?: string | null;
  category_id?: string | null;
  category_name?: string | null;
  duration_min: number;
  base_price: string;
  advance_type: string;
  advance_value: string;
}

interface StaffOption {
  staff_id: string;
  display_name: string;
  designation: string;
  photo_url?: string | null;
}

interface AvailableSlot {
  start_at: string;
  end_at: string;
  local_start_time: string;
  local_end_time: string;
  staff_id: string;
  staff_name: string;
  service_id: string;
  service_name: string;
  duration_min: number;
  price: string;
}

interface AppliedRuleSummary {
  rule_id?: string;
  rule_name: string;
  rule_type: string;
  adjustment_type: string;
  adjustment_value: string;
  calculated_amount: string;
  description?: string;
}

interface QuoteData {
  subtotal: string;
  discount_total: string;
  surge_total: string;
  tax_total: string;
  grand_total: string;
  advance_required: string;
  advance_paid: string;
  wallet_available?: string;
  wallet_applied?: string;
  payable_now?: string;
  balance_due: string;
  applied_rules: AppliedRuleSummary[];
}

interface BookingConfirmation {
  booking_reference: string;
  appointment_id: string;
  status: string;
  status_label: string;
  branch_name: string;
  branch_address: string;
  branch_phone: string;
  stylist_name: string;
  service_name: string;
  duration_min: number;
  start_at: string;
  end_at: string;
  local_start_time: string;
  local_end_time: string;
  local_date: string;
  subtotal: string;
  discount_total?: string;
  surge_total?: string;
  grand_total?: string;
  advance_required: string;
  advance_paid: string;
  wallet_applied?: string;
  balance_due: string;
  deposit_policy_note: string;
  calendar_ics: string;
  payment_url?: string | null;
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

export default function CustomerBookingPage() {
  const { customer, isLoading: authLoading, openAuthModal, refreshProfile, getAuthHeaders } = useCustomerAuth();
  const routeParams = useParams<{ branchSlug?: string }>();
  const initialBranchSlug =
    typeof routeParams?.branchSlug === "string" ? routeParams.branchSlug : undefined;
  // Step State: 1 = Services, 2 = Stylist & Slot, 3 = Client Details, 4 = Review, 5 = Confirmed
  const [currentStep, setCurrentStep] = useState<number>(1);
  const prevStepRef = useRef<number>(1);
  const isPopStateRef = useRef<boolean>(false);

  // Keep browser history synchronized so Back button steps back 1 step at a time
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!window.history.state || typeof window.history.state.bookingStep !== "number") {
      window.history.replaceState({ ...(window.history.state || {}), bookingStep: 1 }, "");
    }

    const onPopState = (event: PopStateEvent) => {
      const targetStep = event.state?.bookingStep;
      if (typeof targetStep === "number" && targetStep >= 1 && targetStep <= 5) {
        isPopStateRef.current = true;
        setCurrentStep(targetStep);
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    };

    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const prev = prevStepRef.current;
    if (isPopStateRef.current) {
      isPopStateRef.current = false;
      prevStepRef.current = currentStep;
      return;
    }
    if (currentStep > prev) {
      window.history.pushState(
        { ...(window.history.state || {}), bookingStep: currentStep },
        ""
      );
    }
    prevStepRef.current = currentStep;
  }, [currentStep]);

  const handleStepBack = useCallback((fallbackStep: number) => {
    if (
      typeof window !== "undefined" &&
      typeof window.history.state?.bookingStep === "number" &&
      window.history.state.bookingStep > 1
    ) {
      window.history.back();
      return;
    }
    setCurrentStep(fallbackStep);
  }, []);

  // Data State
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState<string>("");
  const [services, setServices] = useState<ServiceItem[]>([]);
  const [categories, setCategories] = useState<{ id: string; name: string }[]>([]);
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>("all");
  const [serviceSearch, setServiceSearch] = useState<string>("");

  // Selected Service & Stylist
  const [selectedService, setSelectedService] = useState<ServiceItem | null>(null);
  const [staffList, setStaffList] = useState<StaffOption[]>([]);
  const [selectedStaffId, setSelectedStaffId] = useState<string>("any");

  // Date & Availability
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [slots, setSlots] = useState<AvailableSlot[]>([]);
  const [isLoadingSlots, setIsLoadingSlots] = useState<boolean>(false);
  const [selectedSlot, setSelectedSlot] = useState<AvailableSlot | null>(null);
  const [availabilityReason, setAvailabilityReason] = useState<string | null>(null);

  // Temporary Slot Hold
  const [activeHoldId, setActiveHoldId] = useState<string | null>(() => {
    if (typeof window !== "undefined") {
      return sessionStorage.getItem("salon360_active_hold_id");
    }
    return null;
  });
  const [holdExpiresAt, setHoldExpiresAt] = useState<Date | null>(null);
  const [holdSecondsRemaining, setHoldSecondsRemaining] = useState<number>(0);
  const [isAcquiringHold, setIsAcquiringHold] = useState<boolean>(false);

  // Client Details Form
  const [clientForm, setClientForm] = useState({
    fullName: "",
    phone: "",
    email: "",
    isSensitive: false,
    allergies: "",
    notes: "",
    whatsappConsent: true,
    marketingConsent: false,
  });

  // Submission & Confirmation State
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const bookingIdemKeyRef = useRef<string | null>(null);
  const [conflictError, setConflictError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<BookingConfirmation | null>(null);
  const [isCopied, setIsCopied] = useState<boolean>(false);

  // Dynamic Quote & Pricing Rules
  const [quote, setQuote] = useState<QuoteData | null>(null);
  const [isLoadingQuote, setIsLoadingQuote] = useState<boolean>(false);
  const [promoCodeInput, setPromoCodeInput] = useState<string>("");
  const [appliedPromoCode, setAppliedPromoCode] = useState<string | null>(null);
  const [promoError, setPromoError] = useState<string | null>(null);

  // Step 24: Referral Code Validation
  const [referralCode, setReferralCode] = useState<string>("");
  const [referralStatus, setReferralStatus] = useState<{
    valid: boolean;
    message: string;
  } | null>(null);
  const [isValidatingReferral, setIsValidatingReferral] = useState<boolean>(false);

  // Step 17: Customer Wallet & Cancellation Policy Summary
  const [walletEligibility, setWalletEligibility] = useState<{
    customer_id?: string | null;
    available_balance: string;
    wallet_auto_apply: boolean;
  } | null>(null);
  const [useWalletCredit, setUseWalletCredit] = useState<boolean>(true);
  const [cancellationPolicySummary, setCancellationPolicySummary] = useState<{
    windows: { hours_before_min: number; outcome: string; credit_percent: number }[];
    credit_validity_days: number;
  } | null>(null);

  // Loading States
  const [isLoadingInitial, setIsLoadingInitial] = useState<boolean>(true);

  const [preselectedServiceId, setPreselectedServiceId] = useState<string | null>(null);
  const [customerCoupons, setCustomerCoupons] = useState<CustomerCoupon[]>([]);

  // Auto-populate client contact form when guest is signed in
  useEffect(() => {
    if (!customer) return;
    setClientForm((prev) => ({
      ...prev,
      fullName: prev.fullName || customer.full_name || "",
      phone: prev.phone || customer.phone_e164 || "",
      email: prev.email || customer.email || "",
      isSensitive: prev.isSensitive || Boolean(customer.is_sensitive),
      allergies: prev.allergies || customer.allergies_sensitivities || "",
      whatsappConsent: customer.whatsapp_opt_in,
      marketingConsent: customer.marketing_opt_in,
    }));
  }, [customer]);

  // Load customer's active coupon codes when signed in
  useEffect(() => {
    if (!customer) {
      setCustomerCoupons([]);
      return;
    }
    let active = true;
    async function fetchCoupons() {
      try {
        const branchQ = selectedBranchId ? `?branch_id=${encodeURIComponent(selectedBranchId)}` : "";
        const res = await fetch(`${API_BASE_URL}/public/customer/coupons${branchQ}`, {
          headers: getAuthHeaders(),
          credentials: "include",
        });
        if (res.ok && active) {
          setCustomerCoupons(await res.json());
        }
      } catch {
        // Ignore silent coupon load failure
      }
    }
    fetchCoupons();
    return () => {
      active = false;
    };
  }, [customer, selectedBranchId, getAuthHeaders]);

  // --------------------------------------------------------------------------
  // 1. INITIAL LOAD: Branches & Catalog
  // --------------------------------------------------------------------------
  useEffect(() => {
    async function loadInitialData() {
      setIsLoadingInitial(true);
      try {
        const searchParams =
          typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
        const requestedBranchId = searchParams?.get("branchId") || null;
        const requestedServiceId = searchParams?.get("serviceId") || null;
        const requestedPromo = searchParams?.get("promo") || null;
        if (requestedServiceId) {
          setPreselectedServiceId(requestedServiceId);
        }
        if (requestedPromo) {
          const cleanPromo = requestedPromo.trim().toUpperCase();
          setPromoCodeInput(cleanPromo);
          setAppliedPromoCode(cleanPromo);
        }

        // Fetch active branches (deduplicated SWR cache shared with landing page)
        const branchData = await fetchPublicBranchesCached<BranchOption[]>();
        setBranches(branchData);
        if (branchData.length > 0) {
          const matchedBranch =
            (requestedBranchId && branchData.find((b) => b.id === requestedBranchId)) ||
            (initialBranchSlug &&
              branchData.find(
                (b) =>
                  b.public_slug?.toLowerCase() === initialBranchSlug.toLowerCase() ||
                  b.code?.toLowerCase() === initialBranchSlug.toLowerCase()
              )) ||
            branchData[0];
          setSelectedBranchId(matchedBranch.id);
        }

        // Set default date to today or tomorrow
        const tomorrow = new Date();
        tomorrow.setDate(tomorrow.getDate() + 1);
        setSelectedDate(tomorrow.toISOString().split("T")[0]);
      } catch (err) {
        console.error("Failed to load initial booking data", err);
      } finally {
        setIsLoadingInitial(false);
      }
    }
    loadInitialData();
  }, []);

  // When selectedBranchId changes, load its catalog and staff
  useEffect(() => {
    if (!selectedBranchId) return;

    async function loadBranchCatalog() {
      try {
        // Load catalog & bookable staff in parallel via shared SWR cache
        const [catData, staffData] = await Promise.all([
          fetchPublicCatalogCached<any>(selectedBranchId).catch(() => null),
          fetchPublicStaffCached<StaffOption[]>(selectedBranchId).catch(() => []),
        ]);

        if (catData) {
          const parsedCategories: { id: string; name: string }[] = [];
          const allServices: ServiceItem[] = [];

          if (catData.categories) {
            catData.categories.forEach((c: any) => {
              const catId = c.category_id || c.id;
              parsedCategories.push({ id: catId, name: c.name });
              if (c.services) {
                c.services.forEach((s: any) => {
                  allServices.push({
                    id: s.service_id,
                    name: s.name,
                    description: s.description,
                    category_id: catId,
                    category_name: c.name,
                    duration_min: s.duration_min,
                    base_price: String(s.base_price ?? s.price ?? "0.00"),
                    advance_type: s.advance_type || "none",
                    advance_value: s.advance_value || "0.00",
                  });
                });
              }
            });
          }
          setCategories(parsedCategories);
          setServices(allServices);
          if (preselectedServiceId) {
            const matchedSvc = allServices.find((s) => s.id === preselectedServiceId);
            if (matchedSvc) {
              setSelectedService(matchedSvc);
              setPreselectedServiceId(null);
            }
          }
        }

        if (Array.isArray(staffData)) {
          setStaffList(staffData);
        }
      } catch (err) {
        console.error("Error loading branch details", err);
      }
    }
    loadBranchCatalog();
  }, [selectedBranchId, preselectedServiceId]);

  // --------------------------------------------------------------------------
  // 2. AVAILABILITY ENGINE QUERY
  // --------------------------------------------------------------------------
  const fetchAvailability = useCallback(async (preserveConflict: boolean = false) => {
    if (!selectedBranchId || !selectedService || !selectedDate) return;

    setIsLoadingSlots(true);
    if (!preserveConflict) {
      setConflictError(null);
    }
    try {
      const queryParams = new URLSearchParams({
        branch_id: selectedBranchId,
        service_id: selectedService.id,
        date: selectedDate,
        slot_interval_min: String(selectedService.duration_min),
        min_notice_minutes: "30",
      });

      if (selectedStaffId !== "any") {
        queryParams.set("staff_id", selectedStaffId);
      }

      const res = await fetch(`${API_BASE_URL}/availability?${queryParams.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setSlots(data.slots || []);
        setAvailabilityReason(data.closed_reason || null);
      } else {
        setSlots([]);
        setAvailabilityReason(null);
      }
    } catch (err) {
      console.error("Failed to query availability engine", err);
      setSlots([]);
    } finally {
      setIsLoadingSlots(false);
    }
  }, [selectedBranchId, selectedService, selectedDate, selectedStaffId]);

  useEffect(() => {
    if (currentStep === 2) {
      fetchAvailability();
    }
  }, [currentStep, fetchAvailability]);

  // --------------------------------------------------------------------------
  // 3. TEMPORARY SLOT HOLD (8-MINUTE COUNTDOWN)
  // --------------------------------------------------------------------------
  const releaseCurrentHold = useCallback(
    async (holdIdToRelease?: string | null) => {
      const targetId =
        holdIdToRelease ||
        activeHoldId ||
        (typeof window !== "undefined" ? sessionStorage.getItem("salon360_active_hold_id") : null);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem("salon360_active_hold_id");
      }
      setActiveHoldId(null);
      setHoldExpiresAt(null);
      setHoldSecondsRemaining(0);
      if (!targetId) return;
      try {
        await fetch(`${API_BASE_URL}/availability/holds/${targetId}`, {
          method: "DELETE",
          keepalive: true,
        });
      } catch {
        // Ignore network errors when releasing tentative hold
      }
    },
    [activeHoldId]
  );

  // Release orphan hold if the page is closed or navigated away
  useEffect(() => {
    const handlePageHide = () => {
      const targetId =
        activeHoldId ||
        (typeof window !== "undefined" ? sessionStorage.getItem("salon360_active_hold_id") : null);
      if (targetId) {
        if (typeof window !== "undefined") {
          sessionStorage.removeItem("salon360_active_hold_id");
        }
        fetch(`${API_BASE_URL}/availability/holds/${targetId}`, {
          method: "DELETE",
          keepalive: true,
        }).catch(() => null);
      }
    };
    window.addEventListener("pagehide", handlePageHide);
    return () => window.removeEventListener("pagehide", handlePageHide);
  }, [activeHoldId]);

  const handleSelectSlot = async (slot: AvailableSlot) => {
    if (isAcquiringHold) return;
    if (
      activeHoldId &&
      selectedSlot?.start_at === slot.start_at &&
      selectedSlot?.staff_id === slot.staff_id
    ) {
      setConflictError(null);
      return;
    }

    const previousHoldId =
      activeHoldId ||
      (typeof window !== "undefined" ? sessionStorage.getItem("salon360_active_hold_id") : null);

    setIsAcquiringHold(true);
    setConflictError(null);
    setSelectedSlot(slot);

    // Atomically replace any previous hold inside the same backend DB transaction
    try {
      const holdRes = await fetch(`${API_BASE_URL}/availability/holds`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: selectedBranchId,
          service_id: selectedService!.id,
          staff_id: slot.staff_id,
          starts_at: slot.start_at,
          duration_min: slot.duration_min,
          hold_duration_minutes: 8,
          replace_hold_id: previousHoldId,
        }),
      });

      if (holdRes.ok) {
        const holdData = await holdRes.json();
        setActiveHoldId(holdData.hold_id);
        if (typeof window !== "undefined") {
          sessionStorage.setItem("salon360_active_hold_id", holdData.hold_id);
        }
        const exp = new Date(holdData.expires_at);
        setHoldExpiresAt(exp);
      } else if (holdRes.status === 409) {
        // Slot is already held or booked!
        setSelectedSlot(null);
        await releaseCurrentHold(previousHoldId);
        setConflictError("This slot was just selected by another client. Please choose another time.");
        fetchAvailability(true);
      }
    } catch (err) {
      console.error("Hold acquisition error", err);
    } finally {
      setIsAcquiringHold(false);
    }
  };

  // Hold Timer Effect
  useEffect(() => {
    if (!holdExpiresAt) return;

    const interval = setInterval(() => {
      const diffSec = Math.floor((holdExpiresAt.getTime() - new Date().getTime()) / 1000);
      if (diffSec <= 0) {
        setHoldSecondsRemaining(0);
        setHoldExpiresAt(null);
        setActiveHoldId(null);
        clearInterval(interval);
      } else {
        setHoldSecondsRemaining(diffSec);
      }
    }, 1000);

    return () => clearInterval(interval);
  }, [holdExpiresAt]);

  const formatCountdown = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs < 10 ? "0" : ""}${secs}`;
  };

  // --------------------------------------------------------------------------
  // DYNAMIC PRICING QUOTE, WALLET & POLICY CALCULATION
  // --------------------------------------------------------------------------
  type WalletEligibilityData = {
    customer_id?: string | null;
    available_balance: string;
    wallet_auto_apply: boolean;
  };
  type CancellationPolicySummaryData = {
    windows: { hours_before_min: number; outcome: string; credit_percent: number }[];
    credit_validity_days: number;
  };
  const policyCacheRef = useRef<Record<string, CancellationPolicySummaryData>>({});
  const walletCacheRef = useRef<Record<string, WalletEligibilityData>>({});
  const quoteCacheRef = useRef<Record<string, QuoteData>>({});
  const quoteAbortRef = useRef<AbortController | null>(null);

  // Clear stale quote only when core appointment selection changes (not on wallet/promo toggles)
  useEffect(() => {
    setQuote(null);
  }, [selectedBranchId, selectedService?.id, selectedSlot?.start_at]);

  // Silent background prefetch of branch cancellation policy & customer wallet eligibility before Step 4
  useEffect(() => {
    if (!selectedBranchId) return;
    const phoneForWallet = (clientForm.phone.trim() || customer?.phone_e164 || "").trim();
    const walletKey = `${selectedBranchId}:${phoneForWallet}`;

    if (!policyCacheRef.current[selectedBranchId]) {
      fetch(`${API_BASE_URL}/cancellations/policy?branch_id=${selectedBranchId}`)
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          if (data) {
            policyCacheRef.current[selectedBranchId] = data;
            setCancellationPolicySummary(data);
          }
        })
        .catch(() => {});
    }

    if (phoneForWallet.length >= 7 && !walletCacheRef.current[walletKey]) {
      fetch(
        `${API_BASE_URL}/wallets/public/eligibility?branch_id=${selectedBranchId}&phone=${encodeURIComponent(
          phoneForWallet
        )}`
      )
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          if (data) {
            walletCacheRef.current[walletKey] = data;
            setWalletEligibility(data);
          }
        })
        .catch(() => {});
    } else if (phoneForWallet.length < 7 && customer) {
      setWalletEligibility({
        customer_id: customer.id,
        available_balance: customer.wallet_balance || "0.00",
        wallet_auto_apply: true,
      });
    }
  }, [selectedBranchId, clientForm.phone, customer]);

  const buildQuoteCacheKey = useCallback(
    (resolvedCustomerId: string | undefined, useWallet: boolean, promo: string | null) => {
      if (!selectedBranchId || !selectedService || !selectedSlot) return null;
      return `${selectedBranchId}:${selectedService.id}:${selectedSlot.staff_id}:${selectedSlot.start_at}:${
        resolvedCustomerId || "anon"
      }:${useWallet ? "1" : "0"}:${promo || ""}`;
    },
    [selectedBranchId, selectedService, selectedSlot]
  );

  const fetchQuote = useCallback(async () => {
    if (!selectedBranchId || !selectedService || !selectedSlot) return;

    const phoneForWallet = (clientForm.phone.trim() || customer?.phone_e164 || "").trim();
    const walletKey = `${selectedBranchId}:${phoneForWallet}`;
    const cachedPolicy = policyCacheRef.current[selectedBranchId];
    const cachedWallet = phoneForWallet.length >= 7 ? walletCacheRef.current[walletKey] : undefined;

    if (cachedPolicy) {
      setCancellationPolicySummary(cachedPolicy);
    }
    if (cachedWallet) {
      setWalletEligibility(cachedWallet);
    } else if (phoneForWallet.length < 7 && customer) {
      setWalletEligibility({
        customer_id: customer.id,
        available_balance: customer.wallet_balance || "0.00",
        wallet_auto_apply: true,
      });
    }

    const immediateCustomerId = customer?.id ?? cachedWallet?.customer_id ?? undefined;
    const walletKnown = Boolean(customer?.id || cachedWallet || phoneForWallet.length < 7);
    const walletReady = phoneForWallet.length < 7 || Boolean(cachedWallet);
    const immediateQuoteKey = walletKnown
      ? buildQuoteCacheKey(
          immediateCustomerId,
          Boolean(immediateCustomerId && useWalletCredit),
          appliedPromoCode || null
        )
      : null;

    if (immediateQuoteKey && quoteCacheRef.current[immediateQuoteKey] && cachedPolicy && walletReady) {
      setPromoError(null);
      setQuote(quoteCacheRef.current[immediateQuoteKey]);
      setIsLoadingQuote(false);
      return;
    }

    quoteAbortRef.current?.abort();
    const controller = new AbortController();
    quoteAbortRef.current = controller;

    setIsLoadingQuote(true);
    setPromoError(null);

    try {
      const requestQuote = async (custId: string | undefined) => {
        const useWal = Boolean(custId && useWalletCredit);
        const promo = appliedPromoCode || null;
        const qKey = buildQuoteCacheKey(custId, useWal, promo);
        if (qKey && quoteCacheRef.current[qKey]) {
          return { ok: true as const, data: quoteCacheRef.current[qKey], errData: null };
        }
        const res = await fetch(`${API_BASE_URL}/pricing/quote`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({
            branch_id: selectedBranchId,
            customer_id: custId,
            use_wallet: useWal,
            promo_code: promo,
            services: [
              {
                service_id: selectedService.id,
                staff_id: selectedSlot.staff_id,
                starts_at: selectedSlot.start_at,
              },
            ],
          }),
        });
        if (res.ok) {
          const data: QuoteData = await res.json();
          if (qKey) quoteCacheRef.current[qKey] = data;
          return { ok: true as const, data, errData: null };
        }
        const errData = await res.json().catch(() => null);
        return { ok: false as const, data: null, errData };
      };

      const policyPromise = cachedPolicy
        ? Promise.resolve(cachedPolicy)
        : fetch(`${API_BASE_URL}/cancellations/policy?branch_id=${selectedBranchId}`, {
            signal: controller.signal,
          }).then(async (r) => {
            if (!r.ok) return null;
            const polData: CancellationPolicySummaryData = await r.json();
            policyCacheRef.current[selectedBranchId] = polData;
            return polData;
          });

      const walletPromise =
        phoneForWallet.length >= 7 && !cachedWallet
          ? fetch(
              `${API_BASE_URL}/wallets/public/eligibility?branch_id=${selectedBranchId}&phone=${encodeURIComponent(
                phoneForWallet
              )}`,
              { signal: controller.signal }
            ).then(async (r) => {
              if (!r.ok) return null;
              const walData: WalletEligibilityData = await r.json();
              walletCacheRef.current[walletKey] = walData;
              return walData;
            })
          : Promise.resolve(cachedWallet ?? null);

      // Run all independent calls concurrently. When customer.id is known (or cached),
      // /pricing/quote starts immediately in parallel with policy/wallet instead of waiting!
      if (immediateCustomerId || phoneForWallet.length < 7) {
        const [polData, walData, quoteOutcome] = await Promise.all([
          policyPromise,
          walletPromise,
          requestQuote(immediateCustomerId),
        ]);
        if (controller.signal.aborted) return;
        if (polData && !cachedPolicy) setCancellationPolicySummary(polData);
        if (walData && !cachedWallet) setWalletEligibility(walData);

        if (quoteOutcome.ok && quoteOutcome.data) {
          setQuote(quoteOutcome.data);
        } else if (appliedPromoCode) {
          setPromoError(
            quoteOutcome.errData?.detail?.message ||
              quoteOutcome.errData?.detail ||
              "Invalid or ineligible promo code."
          );
          setAppliedPromoCode(null);
        }
      } else {
        const [polData, walData] = await Promise.all([policyPromise, walletPromise]);
        if (controller.signal.aborted) return;
        if (polData && !cachedPolicy) setCancellationPolicySummary(polData);
        if (walData && !cachedWallet) setWalletEligibility(walData);

        const resolvedId = walData?.customer_id || undefined;
        const quoteOutcome = await requestQuote(resolvedId);
        if (controller.signal.aborted) return;

        if (quoteOutcome.ok && quoteOutcome.data) {
          setQuote(quoteOutcome.data);
        } else if (appliedPromoCode) {
          setPromoError(
            quoteOutcome.errData?.detail?.message ||
              quoteOutcome.errData?.detail ||
              "Invalid or ineligible promo code."
          );
          setAppliedPromoCode(null);
        }
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      console.error("Quote calculation error", err);
    } finally {
      if (quoteAbortRef.current === controller) {
        setIsLoadingQuote(false);
      }
    }
  }, [
    selectedBranchId,
    selectedService,
    selectedSlot,
    clientForm.phone,
    customer,
    useWalletCredit,
    appliedPromoCode,
    buildQuoteCacheKey,
  ]);

  // Silent quote prefetch while user is on Step 3 (contact details) so Step 4 renders pricing instantly
  useEffect(() => {
    if (currentStep !== 3 || !selectedBranchId || !selectedService || !selectedSlot) return;
    const phoneForWallet = (clientForm.phone.trim() || customer?.phone_e164 || "").trim();
    const walletKey = `${selectedBranchId}:${phoneForWallet}`;
    const custId = customer?.id ?? walletCacheRef.current[walletKey]?.customer_id ?? undefined;
    if (!custId && phoneForWallet.length >= 7) return;

    const useWal = Boolean(custId && useWalletCredit);
    const promo = appliedPromoCode || null;
    const qKey = buildQuoteCacheKey(custId, useWal, promo);
    if (!qKey || quoteCacheRef.current[qKey]) return;

    const controller = new AbortController();
    fetch(`${API_BASE_URL}/pricing/quote`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        branch_id: selectedBranchId,
        customer_id: custId,
        use_wallet: useWal,
        promo_code: promo,
        services: [
          {
            service_id: selectedService.id,
            staff_id: selectedSlot.staff_id,
            starts_at: selectedSlot.start_at,
          },
        ],
      }),
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: QuoteData | null) => {
        if (data && !controller.signal.aborted) {
          quoteCacheRef.current[qKey] = data;
          setQuote(data);
        }
      })
      .catch(() => {});

    return () => controller.abort();
  }, [
    currentStep,
    selectedBranchId,
    selectedService,
    selectedSlot,
    clientForm.phone,
    customer,
    useWalletCredit,
    appliedPromoCode,
    buildQuoteCacheKey,
  ]);

  const handleValidateReferral = async () => {
    if (!selectedBranchId || !referralCode.trim()) return;
    setIsValidatingReferral(true);
    setReferralStatus(null);
    try {
      const res = await fetch(`${API_BASE_URL}/public/referrals/validate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: selectedBranchId,
          code: referralCode.trim().toUpperCase(),
          referee_phone: clientForm.phone.trim() || null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setReferralStatus({
          valid: false,
          message: data?.detail?.message || data?.detail || "Invalid referral code.",
        });
      } else {
        setReferralStatus({ valid: data.valid, message: data.message });
      }
    } catch {
      setReferralStatus({ valid: false, message: "Could not validate referral code right now." });
    } finally {
      setIsValidatingReferral(false);
    }
  };

  useEffect(() => {
    if (currentStep === 4) {
      fetchQuote();
    }
  }, [currentStep, fetchQuote]);

  // --------------------------------------------------------------------------
  // 4. SUBMIT BOOKING
  // --------------------------------------------------------------------------
  const handleSubmitBooking = async () => {
    if (isSubmitting) return;
    if (!selectedBranchId || !selectedService || !selectedSlot) return;

    if (!clientForm.fullName.trim() || clientForm.fullName.length < 2) {
      setSubmitError("Please provide your full name.");
      return;
    }
    if (!clientForm.phone.trim()) {
      setSubmitError("Please provide a valid contact number.");
      return;
    }

    setIsSubmitting(true);
    setConflictError(null);
    setSubmitError(null);

    if (!bookingIdemKeyRef.current) {
      bookingIdemKeyRef.current =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? `web-${crypto.randomUUID()}`
          : `web-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    }

    try {
      const payload = {
        branch_id: selectedBranchId,
        idempotency_key: bookingIdemKeyRef.current,
        full_name: clientForm.fullName.trim(),
        phone: clientForm.phone.trim(),
        email: clientForm.email.trim() || null,
        services: [
          {
            service_id: selectedService.id,
            staff_id: selectedSlot.staff_id,
            starts_at: selectedSlot.start_at,
          },
        ],
        notes: clientForm.notes.trim() || null,
        is_sensitive: clientForm.isSensitive,
        allergies_sensitivities: clientForm.isSensitive ? clientForm.allergies.trim() || null : null,
        marketing_opt_in: clientForm.marketingConsent,
        whatsapp_opt_in: clientForm.whatsappConsent,
        hold_id: activeHoldId,
        promo_code: appliedPromoCode || null,
        referral_code: referralStatus?.valid ? referralCode.trim().toUpperCase() : null,
        use_wallet: Boolean(
          walletEligibility && parseFloat(walletEligibility.available_balance) > 0 && useWalletCredit
        ),
      };

      const res = await fetch(`${API_BASE_URL}/public/bookings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (res.ok) {
        const conf: BookingConfirmation = await res.json();
        bookingIdemKeyRef.current = null;
        setConfirmation(conf);
        if (typeof window !== "undefined") {
          sessionStorage.removeItem("salon360_active_hold_id");
          window.scrollTo({ top: 0, behavior: "smooth" });
        }
        setActiveHoldId(null);
        setHoldExpiresAt(null);
        setHoldSecondsRemaining(0);
        setCurrentStep(5); // Go to confirmed screen immediately
        if (customer) {
          Promise.resolve(refreshProfile()).catch(() => {});
        }
        if (conf.status === "pending_payment" && conf.payment_url && typeof window !== "undefined") {
          window.location.href = conf.payment_url;
        }
      } else if (res.status === 409) {
        bookingIdemKeyRef.current = null;
        // GiST Exclusion Conflict (Stale Slot)
        if (typeof window !== "undefined") {
          sessionStorage.removeItem("salon360_active_hold_id");
        }
        setActiveHoldId(null);
        setHoldExpiresAt(null);
        setHoldSecondsRemaining(0);
        setSelectedSlot(null);
        setConflictError(
          "We apologize! The stylist's slot was just booked by another client during your reservation. Please choose another time."
        );
        setCurrentStep(2); // Send back to slot selection
        fetchAvailability(true);
      } else {
        const rawText = await res.text().catch(() => "");
        let err: any = null;
        try {
          err = rawText ? JSON.parse(rawText) : null;
        } catch {
          err = null;
        }
        setSubmitError(
          err?.detail ||
            err?.error?.message ||
            (rawText && rawText.length < 180 ? rawText : null) ||
            "Failed to book appointment. Please check your details."
        );
      }
    } catch (err) {
      setSubmitError("Network error while submitting your booking. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  // --------------------------------------------------------------------------
  // 5. DOWNLOAD .ICS CALENDAR
  // --------------------------------------------------------------------------
  const handleDownloadIcs = () => {
    if (!confirmation) return;
    const blob = new Blob([confirmation.calendar_ics], { type: "text/calendar;charset=utf-8" });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `salon360-appointment-${confirmation.booking_reference}.ics`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  // Filtered Services List
  const filteredServices = useMemo(() => {
    return services.filter((s) => {
      if (selectedCategoryId !== "all" && s.category_id !== selectedCategoryId) return false;
      if (serviceSearch.trim()) {
        const q = serviceSearch.toLowerCase();
        return (
          s.name.toLowerCase().includes(q) ||
          (s.description && s.description.toLowerCase().includes(q))
        );
      }
      return true;
    });
  }, [services, selectedCategoryId, serviceSearch]);

  // Next 14 days date strip generator
  const availableDates = useMemo(() => {
    const list = [];
    const today = new Date();
    for (let i = 0; i < 14; i++) {
      const d = new Date();
      d.setDate(today.getDate() + i);
      const iso = d.toISOString().split("T")[0];
      const weekday = d.toLocaleDateString("en-IN", { weekday: "short" });
      const dayNum = d.getDate();
      const month = d.toLocaleDateString("en-IN", { month: "short" });
      list.push({ iso, weekday, dayNum, month, isToday: i === 0 });
    }
    return list;
  }, []);

  const activeBranch = branches.find((b) => b.id === selectedBranchId) || branches[0];

  // ============================================================================
  // RENDER
  // ============================================================================

  return (
    <div className="min-h-screen bg-[#FAF7F2] text-[#231F20] flex flex-col relative overflow-x-clip">
      {/* Top Quiet-Luxury Header */}
      <header className="border-b border-[#E8DFD5] bg-[#FAF7F2]/95 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-6xl mx-auto px-3 sm:px-6 py-3 flex items-center justify-between gap-2 sm:gap-3">
          <Link href="/" className="flex items-center gap-2.5 group min-w-0">
            <div className="w-9 h-9 rounded-full border border-[#C4A46C]/70 bg-white text-[#231F20] flex items-center justify-center shrink-0 transition-colors group-hover:border-[#B87C76]">
              <span className="font-editorial text-lg font-semibold">S</span>
            </div>
            <div className="min-w-0">
              <span className="font-editorial font-semibold tracking-tight text-lg text-[#231F20] block truncate">
                {activeBranch ? activeBranch.name : "Salon360"}
              </span>
              <p className="text-[10px] uppercase tracking-[0.18em] text-[#7A6F6A] font-medium hidden sm:block">
                Appointment Concierge
              </p>
            </div>
          </Link>

          <div className="flex items-center gap-2 shrink-0">
            {/* Branch Selector Pill if multiple branches exist */}
            {branches.length > 1 && currentStep < 5 && (
              <div className="hidden sm:flex items-center gap-1.5 bg-white px-3 py-1.5 rounded-full border border-[#E8DFD5] text-xs">
                <Building2 className="w-3.5 h-3.5 text-[#B87C76]" />
                <select
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                  className="bg-transparent text-xs font-medium text-[#231F20] outline-none cursor-pointer"
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Active Hold Countdown Badge */}
            {holdSecondsRemaining > 0 && currentStep >= 2 && currentStep < 5 && (
              <div className="flex items-center gap-1.5 bg-[#FDF1EC] border border-[#EED6CC] text-[#7B5955] px-2.5 sm:px-3 py-1.5 rounded-full text-[11px] sm:text-xs font-semibold">
                <Clock className="w-3.5 h-3.5 text-[#B87C76]" />
                <span>Held {formatCountdown(holdSecondsRemaining)}</span>
              </div>
            )}

            {/* Customer Profile & Wallet Quick Button */}
            {customer ? (
              <Link
                href="/account"
                className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-full border border-[#E8DFD5] bg-white hover:border-[#B87C76] text-xs font-medium transition-colors"
              >
                {customer.profile_image_url ? (
                  <img
                    src={customer.profile_image_url}
                    alt={customer.full_name}
                    className="w-5 h-5 rounded-full object-cover"
                  />
                ) : (
                  <Wallet className="w-3.5 h-3.5 text-[#B87C76]" />
                )}
                <span className="hidden md:inline max-w-[90px] truncate text-[#231F20]">
                  {customer.full_name}
                </span>
                <span className="text-[#6F4E4A] font-semibold">
                  ₹{Number(customer.wallet_balance || 0).toLocaleString("en-IN")}
                </span>
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => openAuthModal("login")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-[#E8DFD5] bg-white hover:border-[#B87C76] text-xs font-medium transition-colors"
              >
                <User className="w-3.5 h-3.5 text-[#B87C76]" />
                <span>Sign In</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Main Split-Screen Container */}
      <main className="flex-1 max-w-6xl mx-auto w-full px-4 py-6 md:py-9 space-y-6">
        {authLoading ? (
          <div className="py-24 flex flex-col items-center justify-center gap-3 text-[#6D5A60]">
            <RefreshCw className="w-6 h-6 animate-spin text-rose-600" />
            <p className="text-xs font-medium">Checking your guest account session...</p>
          </div>
        ) : !customer ? (
          <div className="max-w-lg mx-auto rounded-3xl border border-rose-100 bg-white p-8 text-center space-y-5 shadow-[0_24px_60px_-20px_rgba(190,64,98,0.2)] my-10 animate-rise-reveal">
            <div className="w-14 h-14 rounded-2xl bg-rose-50 border border-rose-100 text-rose-600 flex items-center justify-center mx-auto animate-float-3d">
              <User className="w-7 h-7" />
            </div>
            <div className="space-y-2">
              <h1 className="font-editorial text-2xl sm:text-3xl font-bold tracking-tight text-[#1D1518]">
                Sign In to Lock Your Salon Chair
              </h1>
              <p className="text-sm text-[#5C4B51] leading-relaxed">
                Sign in or create your guest account to reserve a live stylist slot,
                apply coupons or wallet credits, and track your booking.
              </p>
            </div>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-1">
              <Button
                type="button"
                onClick={() =>
                  openAuthModal(
                    "login",
                    null,
                    "Sign in with your phone or email to continue booking."
                  )
                }
                className="btn-shimmer w-full sm:w-auto px-6 rounded-full"
              >
                Sign In to Book
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  openAuthModal(
                    "register",
                    null,
                    "Create or claim your guest account to book an appointment."
                  )
                }
                className="w-full sm:w-auto px-6 rounded-full"
              >
                Create Guest Account
              </Button>
            </div>
            <div className="pt-2">
              <Link
                href="/"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#6D5A60] hover:text-rose-600"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Return to Landing Page
              </Link>
            </div>
          </div>
        ) : (
          <div className="grid lg:grid-cols-12 gap-7 items-start">
            <div className={`${currentStep < 5 ? "lg:col-span-8 min-w-0" : "lg:col-span-12 max-w-3xl mx-auto w-full min-w-0"} space-y-6`}>
        {/* Quiet Luxury Pill Stepper (Steps 1 to 4) */}
        {currentStep < 5 && (
          <div className="rounded-md bg-white border border-[#E8DFD5] p-2 sm:p-2.5">
            <div className="grid grid-cols-4 gap-1.5 sm:gap-2 text-xs">
              {[
                { num: 1, label: "Treatment" },
                { num: 2, label: "Date & Stylist" },
                { num: 3, label: "Details" },
                { num: 4, label: "Confirm" },
              ].map((st) => {
                const active = currentStep === st.num;
                const done = currentStep > st.num;
                return (
                  <div
                    key={st.num}
                    className={`flex items-center justify-center sm:justify-start gap-2 rounded-sm px-2 py-2 transition-colors ${
                      active
                        ? "bg-[#231F20] text-white"
                        : done
                        ? "bg-[#FDF1EC] text-[#7B5955] border border-[#EED6CC]"
                        : "bg-[#FAF7F2] text-[#7A6F6A]"
                    }`}
                  >
                    <span
                      className={`w-5 h-5 rounded-full flex items-center justify-center text-[11px] font-semibold shrink-0 ${
                        active
                          ? "bg-white text-[#231F20]"
                          : done
                          ? "bg-[#B87C76] text-white"
                          : "bg-white border border-[#E8DFD5] text-[#7A6F6A]"
                      }`}
                    >
                      {done ? "✓" : st.num}
                    </span>
                    <span className="hidden sm:inline font-medium truncate">
                      {st.label}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Conflict / Stale Slot Alert Banner */}
        {conflictError && (
          <div className="p-4 rounded-xl border border-rose-300 dark:border-rose-900 bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-200 text-xs flex items-start gap-3 animate-in fade-in">
            <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold text-sm">Time Slot No Longer Available</p>
              <p className="mt-0.5">{conflictError}</p>
            </div>
          </div>
        )}

        {/* ==================================================================== */}
        {/* STEP 1: SERVICE BROWSER & SELECTION */}
        {/* ==================================================================== */}
        {currentStep === 1 && (
          <div className="space-y-5 animate-rise-reveal">
            <div>
              <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.18em] text-rose-600">
                <Sparkles className="w-3.5 h-3.5" /> Step 1 of 4
              </span>
              <h2 className="font-editorial text-2xl md:text-3xl font-bold tracking-tight text-[#1D1518] mt-1">
                Select Your Salon Treatment
              </h2>
              <p className="text-xs sm:text-sm text-[#5C4B51] mt-1">
                Browse curated salon rituals available at {activeBranch?.name || "our salon"}.
              </p>
            </div>

            {/* Category Filter Pills & Search */}
            <div className="flex flex-col sm:flex-row gap-3">
              <div className="flex items-center gap-1.5 overflow-x-auto pb-1 scrollbar-none text-xs">
                <button
                  onClick={() => setSelectedCategoryId("all")}
                  className={`px-3 py-1.5 rounded-xl font-semibold whitespace-nowrap transition-all ${
                    selectedCategoryId === "all"
                      ? "bg-primary text-primary-foreground shadow-subtle"
                      : "bg-muted/70 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  All Treatments
                </button>
                {categories.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => setSelectedCategoryId(c.id)}
                    className={`px-3 py-1.5 rounded-xl font-semibold whitespace-nowrap transition-all ${
                      selectedCategoryId === c.id
                        ? "bg-primary text-primary-foreground shadow-subtle"
                        : "bg-muted/70 text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {c.name}
                  </button>
                ))}
              </div>

              <div className="sm:w-64 shrink-0">
                <Input
                  placeholder="Search treatment..."
                  value={serviceSearch}
                  onChange={(e) => setServiceSearch(e.target.value)}
                  className="text-xs h-9"
                />
              </div>
            </div>

            {/* Service Cards Grid */}
            {filteredServices.length === 0 ? (
              <div className="p-8 text-center border border-dashed border-border rounded-2xl bg-card/60">
                <Scissors className="w-8 h-8 text-muted-foreground mx-auto mb-2 opacity-50" />
                <p className="text-xs font-semibold text-foreground">No services found</p>
                <p className="text-[11px] text-muted-foreground mt-0.5">
                  Try adjusting your search query or category filter.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {filteredServices.map((srv) => {
                  const isSelected = selectedService?.id === srv.id;
                  return (
                    <div
                      key={srv.id}
                      onClick={() => setSelectedService(srv)}
                      className={`p-5 rounded-md border transition-all cursor-pointer relative flex flex-col justify-between ${
                        isSelected
                          ? "border-[#B87C76] bg-[#FDF1EC] shadow-sm"
                          : "border-[#E8DFD5] bg-white hover:border-[#C4A46C]"
                      }`}
                    >
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <h4 className="font-editorial font-semibold text-lg text-[#231F20]">
                            {srv.name}
                          </h4>
                          <span className="font-semibold text-sm text-[#231F20] shrink-0">
                            ₹{srv.base_price}
                          </span>
                        </div>
                        {srv.description && (
                          <p className="text-xs text-[#5F5753] mt-1.5 line-clamp-2 leading-relaxed">
                            {srv.description}
                          </p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-3.5 mt-3 border-t border-[#E8DFD5]/80 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="flex items-center gap-1 text-[11px] text-[#6E6560] font-medium">
                            <Clock className="w-3 h-3 text-[#B87C76]" />
                            {srv.duration_min} mins
                          </span>
                          {srv.category_name && (
                            <Badge variant="outline" className="text-[10px] py-0 px-2 border-[#E8DFD5] text-[#6E6560] bg-[#FAF7F2]">
                              {srv.category_name}
                            </Badge>
                          )}
                        </div>

                        <Button
                          size="sm"
                          variant={isSelected ? "primary" : "outline"}
                          className="h-8 rounded-full px-4 text-xs font-medium shrink-0"
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedService(srv);
                            setCurrentStep(2);
                          }}
                        >
                          {isSelected ? "Selected ✓" : "Select"}
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Bottom sticky tray when a service is selected */}
            {selectedService && (
              <div className="sticky bottom-3 z-30 p-3.5 rounded-2xl border border-[#B87C76]/40 bg-white/95 backdrop-blur-md shadow-elevation flex flex-col sm:flex-row sm:items-center justify-between gap-3 animate-in slide-in-from-bottom-2">
                <div className="min-w-0">
                  <span className="text-[10px] uppercase font-bold text-[#7A6F6A] tracking-wider">
                    Selected Treatment
                  </span>
                  <p className="font-bold text-sm text-[#231F20] truncate">
                    {selectedService.name} • ₹{selectedService.base_price} ({selectedService.duration_min}m)
                  </p>
                </div>
                <Button
                  size="sm"
                  onClick={() => {
                    setCurrentStep(2);
                    if (typeof window !== "undefined") window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                  className="w-full sm:w-auto gap-1.5 text-xs font-bold shrink-0"
                >
                  Choose Date & Time <ArrowRight className="w-3.5 h-3.5" />
                </Button>
              </div>
            )}
          </div>
        )}

        {/* ==================================================================== */}
        {/* STEP 2: STYLIST, DATE & REAL-TIME AVAILABILITY */}
        {/* ==================================================================== */}
        {currentStep === 2 && selectedService && (
          <div className="space-y-6 animate-in fade-in">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-xl md:text-2xl font-black tracking-tight text-foreground">
                  Pick Stylist & Appointment Time
                </h2>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Treatment: <span className="font-semibold text-foreground">{selectedService.name}</span> (
                  {selectedService.duration_min} mins)
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  releaseCurrentHold();
                  setSelectedSlot(null);
                  handleStepBack(1);
                }}
                className="text-xs gap-1"
              >
                <ArrowLeft className="w-3 h-3" /> Change Service
              </Button>
            </div>

            {/* Stylist Selector */}
            <div className="space-y-2">
              <label className="text-xs font-bold text-foreground">Select Stylist</label>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                {/* Option: Any Available Stylist */}
                <div
                  onClick={() => setSelectedStaffId("any")}
                  className={`p-3 rounded-xl border cursor-pointer transition-all text-center ${
                    selectedStaffId === "any"
                      ? "border-primary bg-primary/10 shadow-subtle"
                      : "border-border bg-card hover:border-primary/40"
                  }`}
                >
                  <div className="w-8 h-8 rounded-full bg-primary/10 text-primary mx-auto flex items-center justify-center font-bold text-xs mb-1">
                    <Sparkles className="w-4 h-4" />
                  </div>
                  <p className="font-bold text-xs text-foreground">Any Stylist</p>
                  <p className="text-[10px] text-muted-foreground">Fastest Available</p>
                </div>

                {/* Specific Stylists */}
                {staffList.map((st) => (
                  <div
                    key={st.staff_id}
                    onClick={() => setSelectedStaffId(st.staff_id)}
                    className={`p-3 rounded-xl border cursor-pointer transition-all text-center ${
                      selectedStaffId === st.staff_id
                        ? "border-primary bg-primary/10 shadow-subtle"
                        : "border-border bg-card hover:border-primary/40"
                    }`}
                  >
                    <div className="w-8 h-8 rounded-full bg-muted text-foreground mx-auto flex items-center justify-center font-bold text-xs mb-1 uppercase">
                      {st.display_name.slice(0, 2)}
                    </div>
                    <p className="font-bold text-xs text-foreground truncate">{st.display_name}</p>
                    <p className="text-[10px] text-muted-foreground truncate">{st.designation}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Date Strip (Next 14 Days) */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs font-bold text-foreground">Select Date</label>
                <span className="text-[11px] text-muted-foreground">
                  Showing next 14 operational days
                </span>
              </div>
              <div className="flex items-center gap-2 overflow-x-auto pb-2 scrollbar-none">
                {availableDates.map((d) => {
                  const isSelected = selectedDate === d.iso;
                  return (
                    <div
                      key={d.iso}
                      onClick={() => setSelectedDate(d.iso)}
                      className={`flex flex-col items-center justify-center min-w-[62px] py-2.5 px-2 rounded-xl border cursor-pointer transition-all shrink-0 ${
                        isSelected
                          ? "border-primary bg-primary text-primary-foreground shadow-elevation"
                          : "border-border bg-card hover:border-primary/40"
                      }`}
                    >
                      <span className="text-[10px] uppercase font-bold opacity-80">{d.weekday}</span>
                      <span className="text-base font-black my-0.5">{d.dayNum}</span>
                      <span className="text-[10px] opacity-80">{d.month}</span>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Available Time Slots Grid */}
            <div className="space-y-3 pt-2 border-t border-border">
              <div className="flex items-center justify-between">
                <div>
                  <h4 className="text-xs font-bold text-foreground flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-primary" />
                    Available Appointment Times
                  </h4>
                  <p className="text-[11px] text-muted-foreground">
                    Live calculated slots from our salon scheduling engine.
                  </p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => fetchAvailability(false)}
                  disabled={isLoadingSlots}
                  className="h-7 text-xs gap-1"
                >
                  <RefreshCw className={`w-3 h-3 ${isLoadingSlots ? "animate-spin" : ""}`} />
                  Refresh
                </Button>
              </div>

              {isLoadingSlots ? (
                <div className="p-8 text-center space-y-2">
                  <RefreshCw className="w-6 h-6 text-primary animate-spin mx-auto" />
                  <p className="text-xs text-muted-foreground">Calculating available openings...</p>
                </div>
              ) : slots.length === 0 ? (
                <div className="p-8 text-center border border-dashed border-border rounded-2xl bg-card/60 space-y-2">
                  <Calendar className="w-8 h-8 text-muted-foreground mx-auto opacity-50" />
                  <p className="text-xs font-semibold text-foreground">
                    No openings found for this date or stylist
                  </p>
                  <p className="text-[11px] text-muted-foreground max-w-sm mx-auto">
                    {availabilityReason ||
                      "Try choosing \"Any Stylist\" or selecting another date on the calendar above."}
                  </p>
                </div>
              ) : (
                <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 gap-2.5">
                  {slots.map((slot, idx) => {
                    const isSelected =
                      selectedSlot?.start_at === slot.start_at &&
                      selectedSlot?.staff_id === slot.staff_id;
                    return (
                      <button
                        key={idx}
                        onClick={() => handleSelectSlot(slot)}
                        className={`py-2 px-2.5 rounded-xl border text-center transition-all ${
                          isSelected
                            ? "border-primary bg-primary text-primary-foreground font-black shadow-elevation"
                            : "border-border bg-card hover:border-primary/50 text-foreground font-semibold"
                        }`}
                      >
                        <span className="text-xs block">{slot.local_start_time}</span>
                        <span className="text-[9px] block opacity-70 truncate mt-0.5">
                          {slot.staff_name.split(" ")[0]}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Bottom Proceed Button */}
            {selectedSlot && (
              <div className="sticky bottom-3 z-30 p-3.5 rounded-2xl border border-[#B87C76]/40 bg-white/95 backdrop-blur-md shadow-elevation flex flex-col sm:flex-row sm:items-center justify-between gap-3 animate-in slide-in-from-bottom-2">
                <div className="min-w-0">
                  <span className="text-[10px] uppercase font-bold text-[#7A6F6A] tracking-wider">
                    Selected Opening
                  </span>
                  <p className="font-bold text-xs text-[#231F20] truncate">
                    {selectedSlot.local_start_time} with {selectedSlot.staff_name}
                  </p>
                </div>
                <Button
                  size="sm"
                  onClick={() => {
                    setCurrentStep(3);
                    if (typeof window !== "undefined") window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                  className="w-full sm:w-auto gap-1.5 text-xs font-bold shrink-0"
                >
                  Enter Details <ArrowRight className="w-3.5 h-3.5" />
                </Button>
              </div>
            )}
          </div>
        )}

        {/* ==================================================================== */}
        {/* STEP 3: CLIENT DETAILS & CONSENT */}
        {/* ==================================================================== */}
        {currentStep === 3 && (
          <div className="space-y-6 animate-in fade-in max-w-xl mx-auto">
            <div>
              <h2 className="text-xl md:text-2xl font-black tracking-tight text-foreground">
                Your Contact & Treatment Details
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                We will send your booking confirmation and reminders to this phone number.
              </p>
            </div>

            <div className="space-y-4">
              <div className="space-y-1">
                <label className="text-xs font-bold text-foreground">
                  Full Name <span className="text-rose-500">*</span>
                </label>
                <Input
                  placeholder="e.g. Devika Mukherjee"
                  value={clientForm.fullName}
                  onChange={(e) => setClientForm({ ...clientForm, fullName: e.target.value })}
                  className="text-xs"
                  required
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-bold text-foreground">
                  WhatsApp Contact Number <span className="text-rose-500">*</span>
                </label>
                <Input
                  placeholder="e.g. 9830012345 or +919830012345"
                  value={clientForm.phone}
                  onChange={(e) => setClientForm({ ...clientForm, phone: e.target.value })}
                  className="text-xs font-mono"
                  required
                />
                <p className="text-[10px] text-muted-foreground">
                  10-digit Indian numbers auto-format to +91.
                </p>
              </div>

              <div className="space-y-1">
                <label className="text-xs font-bold text-foreground">Email Address (Optional)</label>
                <Input
                  type="email"
                  placeholder="you@example.com"
                  value={clientForm.email}
                  onChange={(e) => setClientForm({ ...clientForm, email: e.target.value })}
                  className="text-xs"
                />
              </div>

              {/* Scalp & Chemical Sensitivities */}
              <div className="p-3.5 rounded-xl border border-rose-200/60 dark:border-rose-900/40 bg-rose-50/20 dark:bg-rose-950/20 space-y-2">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={clientForm.isSensitive}
                    onChange={(e) => setClientForm({ ...clientForm, isSensitive: e.target.checked })}
                    className="rounded text-rose-600 focus:ring-rose-500 h-4 w-4"
                  />
                  <span className="text-xs text-rose-900 dark:text-rose-200 font-bold flex items-center gap-1.5">
                    <Heart className="w-3.5 h-3.5 text-rose-600" />
                    I have sensitive scalp, chemical or cosmetic product allergies
                  </span>
                </label>
                {clientForm.isSensitive && (
                  <div className="pt-1">
                    <textarea
                      placeholder="Please describe any bleach, ammonia, latex, or PPD sensitivities so our stylist can prepare..."
                      value={clientForm.allergies}
                      onChange={(e) => setClientForm({ ...clientForm, allergies: e.target.value })}
                      className="w-full text-xs p-2.5 rounded-lg border border-rose-200 dark:border-rose-900 bg-background resize-none h-16"
                    />
                  </div>
                )}
              </div>

              {/* Special Requests */}
              <div className="space-y-1">
                <label className="text-xs font-bold text-foreground">
                  Special Requests / Hair Notes (Optional)
                </label>
                <textarea
                  placeholder="Hair length, past coloring history, or styling preferences..."
                  value={clientForm.notes}
                  onChange={(e) => setClientForm({ ...clientForm, notes: e.target.value })}
                  className="w-full text-xs p-2.5 rounded-lg border border-input bg-background resize-none h-16"
                />
              </div>

              {/* Referral Code (Optional) */}
              <div className="p-3.5 rounded-xl border border-border bg-card space-y-2">
                <label className="text-xs font-bold text-foreground block">
                  Friend Referral Code (Optional)
                </label>
                <div className="flex gap-2">
                  <Input
                    placeholder="e.g. SLNA1B2C3"
                    value={referralCode}
                    onChange={(e) => {
                      setReferralCode(e.target.value.toUpperCase());
                      setReferralStatus(null);
                    }}
                    className="text-xs uppercase"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleValidateReferral}
                    disabled={isValidatingReferral || !referralCode.trim()}
                    className="text-xs shrink-0"
                  >
                    {isValidatingReferral ? "Checking..." : "Verify"}
                  </Button>
                </div>
                {referralStatus && (
                  <p
                    className={`text-[11px] font-medium ${
                      referralStatus.valid ? "text-emerald-600" : "text-rose-600"
                    }`}
                  >
                    {referralStatus.message}
                  </p>
                )}
              </div>

              {/* Consents */}
              <div className="p-3.5 rounded-xl border border-border bg-card space-y-2">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={clientForm.whatsappConsent}
                    onChange={(e) =>
                      setClientForm({ ...clientForm, whatsappConsent: e.target.checked })
                    }
                    className="rounded text-primary focus:ring-primary h-4 w-4"
                  />
                  <span className="text-xs text-foreground font-medium flex items-center gap-1.5">
                    <MessageCircle className="w-3.5 h-3.5 text-emerald-500" />
                    Receive booking confirmation & reminder on WhatsApp
                  </span>
                </label>

                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={clientForm.marketingConsent}
                    onChange={(e) =>
                      setClientForm({ ...clientForm, marketingConsent: e.target.checked })
                    }
                    className="rounded text-primary focus:ring-primary h-4 w-4"
                  />
                  <span className="text-xs text-muted-foreground">
                    Send me seasonal offers, birthday treats, and salon promotions
                  </span>
                </label>
              </div>

              <div className="flex items-center justify-between pt-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => handleStepBack(2)}
                  className="text-xs gap-1"
                >
                  <ArrowLeft className="w-3 h-3" /> Back
                </Button>
                <Button
                  size="sm"
                  onClick={() => {
                    if (!clientForm.fullName.trim() || !clientForm.phone.trim()) {
                      alert("Please fill in your name and phone number.");
                      return;
                    }
                    setCurrentStep(4);
                  }}
                  className="gap-1.5 text-xs font-bold"
                >
                  Review Booking <ArrowRight className="w-3.5 h-3.5" />
                </Button>
              </div>
            </div>
          </div>
        )}

        {/* ==================================================================== */}
        {/* STEP 4: REVIEW & CONFIRM */}
        {/* ==================================================================== */}
        {currentStep === 4 && selectedService && selectedSlot && (
          <div className="space-y-6 animate-in fade-in max-w-lg mx-auto">
            <div>
              <h2 className="text-xl md:text-2xl font-black tracking-tight text-foreground">
                Review & Confirm Booking
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Please verify your appointment summary before final confirmation.
              </p>
            </div>

            {/* Summary Card */}
            <Card className="border-border shadow-elevation overflow-hidden">
              <CardHeader className="bg-muted/40 py-3.5 px-5 border-b border-border">
                <span className="text-[10px] uppercase font-bold text-muted-foreground tracking-wider">
                  Salon Appointment
                </span>
                <CardTitle className="text-base font-black text-foreground">
                  {selectedService.name}
                </CardTitle>
              </CardHeader>

              <CardContent className="p-5 space-y-4 text-xs">
                {/* Details Breakdown */}
                <div className="space-y-2.5 pb-4 border-b border-border">
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground flex items-center gap-1.5">
                      <Building2 className="w-3.5 h-3.5 text-primary" /> Branch:
                    </span>
                    <span className="font-semibold text-foreground">{activeBranch?.name}</span>
                  </div>

                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground flex items-center gap-1.5">
                      <User className="w-3.5 h-3.5 text-primary" /> Stylist:
                    </span>
                    <span className="font-semibold text-foreground">{selectedSlot.staff_name}</span>
                  </div>

                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground flex items-center gap-1.5">
                      <Calendar className="w-3.5 h-3.5 text-primary" /> Date & Time:
                    </span>
                    <span className="font-semibold text-foreground">
                      {selectedSlot.local_start_time} • {selectedDate}
                    </span>
                  </div>

                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-primary" /> Duration:
                    </span>
                    <span className="font-semibold text-foreground">
                      {selectedService.duration_min} minutes
                    </span>
                  </div>

                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground flex items-center gap-1.5">
                      <Phone className="w-3.5 h-3.5 text-primary" /> Client:
                    </span>
                    <span className="font-semibold text-foreground">
                      {clientForm.fullName} ({clientForm.phone})
                    </span>
                  </div>
                </div>

                {/* Promo Code Input */}
                <div className="space-y-2 pb-2 border-b border-border/60">
                  <div className="flex items-center justify-between gap-2">
                    <label className="text-[11px] font-bold text-foreground block">
                      Coupon / Promo Code
                    </label>
                    {!customer && (
                      <button
                        type="button"
                        onClick={() => openAuthModal("login")}
                        className="text-[11px] font-semibold text-primary hover:underline"
                      >
                        Sign in for wallet &amp; saved coupons
                      </button>
                    )}
                  </div>
                  {customerCoupons.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {customerCoupons.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => {
                            setPromoCodeInput(c.code);
                            setAppliedPromoCode(c.code);
                          }}
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold border transition-colors ${
                            appliedPromoCode === c.code
                              ? "bg-primary text-primary-foreground border-primary"
                              : "bg-accent/60 text-accent-foreground border-primary/20 hover:bg-accent"
                          }`}
                        >
                          <Tag className="w-3 h-3" />
                          <span>{c.code}</span>
                          <span className="font-normal">
                            (
                            {c.adjustment_type === "percent"
                              ? `${c.adjustment_value}%`
                              : `₹${c.adjustment_value}`}
                            )
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                  <div className="flex gap-2">
                    <Input
                      placeholder="Enter coupon / promo code"
                      value={promoCodeInput}
                      onChange={(e) => setPromoCodeInput(e.target.value.toUpperCase())}
                      className="text-xs uppercase h-8"
                    />
                    {appliedPromoCode ? (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setAppliedPromoCode(null);
                          setPromoCodeInput("");
                          setPromoError(null);
                        }}
                        className="h-8 text-xs shrink-0"
                      >
                        Remove ({appliedPromoCode})
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={!promoCodeInput.trim() || isLoadingQuote}
                        onClick={() => setAppliedPromoCode(promoCodeInput.trim().toUpperCase())}
                        className="h-8 text-xs shrink-0"
                      >
                        Apply
                      </Button>
                    )}
                  </div>
                  {promoError && <p className="text-[11px] text-rose-600 font-medium">{promoError}</p>}
                </div>

                {/* Price Ledger */}
                <div className="space-y-2 pt-1 text-xs">
                  {isLoadingQuote && !quote ? (
                    <div className="py-2 text-center text-muted-foreground animate-pulse">
                      Calculating real-time discounts & pricing rules...
                    </div>
                  ) : (
                    <>
                      {isLoadingQuote && (
                        <div className="flex items-center justify-end gap-1.5 text-[11px] text-primary animate-pulse">
                          <RefreshCw className="w-3 h-3 animate-spin" />
                          <span>Updating pricing...</span>
                        </div>
                      )}
                      <div className="flex items-center justify-between text-muted-foreground">
                        <span>Base Catalog Price:</span>
                        <span>₹{quote?.subtotal || selectedService.base_price}</span>
                      </div>

                      {/* Itemized Applied Pricing Rules */}
                      {quote?.applied_rules && quote.applied_rules.length > 0 && (
                        <div className="space-y-1 py-1 border-y border-border/60">
                          {quote.applied_rules.map((rule, idx) => {
                            const isDiscount =
                              ["off_peak_discount", "promotional", "membership"].includes(rule.rule_type) ||
                              parseFloat(rule.calculated_amount) < 0;
                            return (
                              <div
                                key={idx}
                                className={`flex items-center justify-between font-medium ${
                                  isDiscount
                                    ? "text-emerald-600 dark:text-emerald-400"
                                    : "text-amber-600 dark:text-amber-400"
                                }`}
                              >
                                <span className="flex items-center gap-1">
                                  {isDiscount ? (
                                    <Sparkles className="w-3 h-3 text-emerald-500" />
                                  ) : (
                                    <AlertTriangle className="w-3 h-3 text-amber-500" />
                                  )}
                                  {rule.rule_name}:
                                </span>
                                <span className="font-mono">
                                  {isDiscount
                                    ? `-₹${rule.calculated_amount.replace("-", "")}`
                                    : `+₹${rule.calculated_amount}`}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {/* Customer Wallet Credit Deduction Checkbox */}
                      {walletEligibility && parseFloat(walletEligibility.available_balance) > 0 && (
                        <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 space-y-1">
                          <label className="flex items-center justify-between cursor-pointer font-semibold text-emerald-700 dark:text-emerald-400">
                            <span className="flex items-center gap-2">
                              <input
                                type="checkbox"
                                checked={useWalletCredit}
                                onChange={(e) => setUseWalletCredit(e.target.checked)}
                              />
                              Deduct Wallet Balance (Available: ₹{walletEligibility.available_balance})
                            </span>
                            <span className="font-mono">
                              {useWalletCredit ? `-₹${quote?.wallet_applied || "0.00"}` : "₹0.00"}
                            </span>
                          </label>
                        </div>
                      )}

                      {parseFloat(quote?.wallet_applied || "0") > 0 && (
                        <div className="flex items-center justify-between text-emerald-700 dark:text-emerald-400 font-semibold">
                          <span>Wallet Credit Deducted:</span>
                          <span className="font-mono">-₹{quote?.wallet_applied}</span>
                        </div>
                      )}

                      {/* Advance Deposit Required */}
                      {parseFloat(quote?.advance_required || "0") > 0 ? (
                        <div className="flex items-center justify-between text-amber-700 dark:text-amber-400 font-semibold">
                          <span>Advance Payable Now (After Wallet):</span>
                          <span>₹{quote?.payable_now ?? quote?.advance_required}</span>
                        </div>
                      ) : null}

                      {/* Balance Due at Counter */}
                      {parseFloat(quote?.advance_required || "0") > 0 ? (
                        <div className="flex items-center justify-between text-muted-foreground">
                          <span>Balance Due at Salon:</span>
                          <span>₹{quote?.balance_due}</span>
                        </div>
                      ) : null}

                      <div className="flex items-center justify-between text-sm font-black text-foreground pt-2 border-t border-border">
                        <span>
                          {parseFloat(quote?.wallet_applied || "0") > 0
                            ? "Total Payable (After Wallet Deduction):"
                            : "Total Net Amount:"}
                        </span>
                        <span className="font-mono">
                          ₹
                          {Math.max(
                            0,
                            parseFloat(quote?.grand_total || selectedService.base_price) -
                              parseFloat(quote?.wallet_applied || "0")
                          ).toFixed(2)}
                        </span>
                      </div>

                      {cancellationPolicySummary && (
                        <div className="p-2.5 rounded-lg bg-muted/50 border border-border/70 text-[11px] text-muted-foreground space-y-1">
                          <strong className="text-foreground block">Salon Cancellation Policy:</strong>
                          {cancellationPolicySummary.windows.map((w, i) => (
                            <div key={i}>
                              &bull; Cancel &ge; {w.hours_before_min}h before:{" "}
                              {w.outcome === "forfeit"
                                ? "Advance forfeited"
                                : `${w.credit_percent}% ${
                                    w.outcome === "refund_to_source" ? "refunded" : "credited to wallet"
                                  }`}
                            </div>
                          ))}
                        </div>
                      )}

                      <p className="text-[11px] text-muted-foreground pt-1 leading-relaxed">
                        {parseFloat(quote?.payable_now ?? quote?.advance_required ?? "0") > 0
                          ? `An advance deposit of ₹${quote?.payable_now ?? quote?.advance_required} is required to secure your booking. The remaining ₹${quote?.balance_due} will be collected at the salon counter.`
                          : "No online advance payment required now. Full balance (after any wallet credit) is settled at the salon."}
                      </p>
                    </>
                  )}
                </div>
              </CardContent>
            </Card>

            {submitError && (
              <div className="p-3.5 rounded-xl border border-rose-300 bg-rose-50 text-rose-800 text-xs flex items-start gap-2.5">
                <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                <span>{submitError}</span>
              </div>
            )}

            <div className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => handleStepBack(3)}
                disabled={isSubmitting}
                className="w-full sm:w-auto text-xs gap-1"
              >
                <ArrowLeft className="w-3 h-3" /> Back
              </Button>
              <Button
                size="sm"
                onClick={handleSubmitBooking}
                isLoading={isSubmitting}
                disabled={isSubmitting}
                className="w-full sm:w-auto gap-1.5 text-xs font-bold py-2.5 sm:py-1.5"
              >
                {isSubmitting ? (
                  "Confirming Booking..."
                ) : (
                  <>
                    Confirm Appointment <CheckCircle2 className="w-4 h-4" />
                  </>
                )}
              </Button>
            </div>
          </div>
        )}

        {/* ==================================================================== */}
        {/* STEP 5: BOOKING CONFIRMATION SCREEN */}
        {/* ==================================================================== */}
        {currentStep === 5 && confirmation && (
          <div className="max-w-xl mx-auto space-y-6 text-center animate-in zoom-in-95 py-4">
            <div className="w-16 h-16 rounded-3xl bg-emerald-100 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400 mx-auto flex items-center justify-center shadow-elevation mb-2">
              <Check className="w-8 h-8 stroke-[3]" />
            </div>

            <div>
              <h2 className="text-2xl md:text-3xl font-black tracking-tight text-foreground">
                Your Appointment is Booked!
              </h2>
              <div className="flex items-center justify-center gap-2 mt-2">
                <span className="font-mono font-bold text-xs bg-muted px-2.5 py-1 rounded-lg border border-border">
                  Ref: {confirmation.booking_reference}
                </span>
                <Badge
                  className={
                    confirmation.status === "confirmed"
                      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 border-emerald-300"
                      : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border-amber-300"
                  }
                >
                  {confirmation.status_label}
                </Badge>
              </div>
              <p className="text-xs text-[#5F5753] mt-3">
                Confirmation queued via Salon360 (WhatsApp: 8670430881 &bull; Email: lucifer404mental@gmail.com).
              </p>
            </div>

            {/* Confirmation Dossier Card */}
            <Card className="text-left border-border shadow-elevation">
              <CardContent className="p-5 space-y-4 text-xs">
                <div className="space-y-2 pb-3 border-b border-border">
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Service:</span>
                    <span className="font-bold text-foreground">{confirmation.service_name}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Stylist:</span>
                    <span className="font-bold text-foreground">{confirmation.stylist_name}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Date & Time:</span>
                    <span className="font-bold text-foreground">
                      {confirmation.local_date} at {confirmation.local_start_time}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Duration:</span>
                    <span className="font-semibold text-foreground">
                      {confirmation.duration_min} mins
                    </span>
                  </div>
                </div>

                {/* Location */}
                <div className="space-y-1 pb-3 border-b border-border text-muted-foreground">
                  <span className="font-bold text-foreground flex items-center gap-1.5">
                    <MapPin className="w-3.5 h-3.5 text-primary" /> {confirmation.branch_name}
                  </span>
                  <p>{confirmation.branch_address}</p>
                  <p className="font-mono text-[11px]">Phone: {confirmation.branch_phone}</p>
                </div>

                {/* Financial Summary */}
                <div className="space-y-1.5 text-xs">
                  <div className="flex items-center justify-between text-muted-foreground">
                    <span>Catalog Subtotal:</span>
                    <span className="font-mono">₹{confirmation.subtotal}</span>
                  </div>
                  {parseFloat(confirmation.discount_total || "0") > 0 && (
                    <div className="flex items-center justify-between text-emerald-600 dark:text-emerald-400">
                      <span>Promotional / Off-Peak Discount:</span>
                      <span className="font-mono">-₹{confirmation.discount_total}</span>
                    </div>
                  )}
                  {parseFloat(confirmation.surge_total || "0") > 0 && (
                    <div className="flex items-center justify-between text-amber-600 dark:text-amber-400">
                      <span>Urgent Booking Adjustment:</span>
                      <span className="font-mono">+₹{confirmation.surge_total}</span>
                    </div>
                  )}
                  {parseFloat(confirmation.wallet_applied || "0") > 0 && (
                    <div className="flex items-center justify-between text-emerald-600 dark:text-emerald-400 font-semibold">
                      <span>Wallet Credit Deducted:</span>
                      <span className="font-mono">-₹{confirmation.wallet_applied}</span>
                    </div>
                  )}
                  <div className="flex items-center justify-between font-bold text-foreground pt-1 border-t border-border/60">
                    <span>Total Amount:</span>
                    <span className="font-mono">
                      ₹{confirmation.grand_total || confirmation.subtotal}
                    </span>
                  </div>
                  {parseFloat(confirmation.wallet_applied || "0") > 0 && (
                    <div className="flex items-center justify-between font-semibold text-foreground">
                      <span>Remaining Balance Due at Salon:</span>
                      <span className="font-mono">₹{confirmation.balance_due}</span>
                    </div>
                  )}
                  <p className="text-[11px] text-muted-foreground leading-relaxed">
                    {confirmation.deposit_policy_note}
                  </p>
                </div>
              </CardContent>
            </Card>

            {/* Advance Deposit Payment CTA (if deposit is required) */}
            {confirmation.status === "pending_payment" && confirmation.payment_url && (
              <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-center space-y-2">
                <div className="text-xs font-bold text-amber-700 dark:text-amber-400">
                  Advance Deposit Required: ₹{confirmation.advance_required}
                </div>
                <p className="text-[11px] text-muted-foreground max-w-sm mx-auto">
                  Complete your advance deposit via our secure payment gateway to guarantee your time slot.
                </p>
                <div className="pt-1">
                  <a
                    href={confirmation.payment_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center justify-center px-5 py-2.5 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground font-bold text-xs gap-2 shadow-elevation transition-all"
                  >
                    <ShieldCheck className="w-4 h-4" /> Pay Advance Deposit (₹{confirmation.advance_required})
                  </a>
                </div>
              </div>
            )}

            {/* Action Buttons: Track Booking, Add to Calendar & WhatsApp */}
            <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
              <Link
                href="/account"
                className="w-full sm:w-auto inline-flex items-center justify-center px-4 py-2 rounded-xl bg-primary text-primary-foreground font-semibold text-xs gap-1.5 shadow-subtle hover:opacity-95 transition-all"
              >
                <ShieldCheck className="w-3.5 h-3.5" /> Track Booking &amp; History
              </Link>

              <Button
                variant="outline"
                size="sm"
                onClick={handleDownloadIcs}
                className="w-full sm:w-auto gap-1.5 text-xs font-semibold"
              >
                <Download className="w-3.5 h-3.5 text-primary" /> Add to Apple / Google Calendar (.ics)
              </Button>

              <a
                href={`https://wa.me/${confirmation.branch_phone.replace("+", "").replace(/\s/g, "")}`}
                target="_blank"
                rel="noopener noreferrer"
                className="w-full sm:w-auto inline-flex items-center justify-center px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs gap-1.5 shadow-subtle transition-all"
              >
                <MessageCircle className="w-3.5 h-3.5" /> Message Reception on WhatsApp
              </a>
            </div>

            <div className="pt-4">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSelectedService(null);
                  setSelectedSlot(null);
                  setConfirmation(null);
                  setCurrentStep(1);
                }}
                className="text-xs text-[#6D5A60] hover:text-rose-600"
              >
                Book Another Treatment
              </Button>
            </div>
          </div>
        )}
            </div>

            {/* Live Quiet-Luxury Concierge Summary Sidebar (Desktop, Steps 1-4) */}
            {currentStep < 5 && (
              <aside className="hidden lg:block lg:col-span-4 sticky top-24">
                <div className="rounded-md bg-white border border-[#E8DFD5] p-6 shadow-[0_14px_40px_-24px_rgba(35,31,32,0.12)] space-y-5">
                  <div className="flex items-center justify-between border-b border-[#E8DFD5] pb-4">
                    <div>
                      <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-[#8B645E]">
                        Live Concierge
                      </p>
                      <h3 className="font-editorial text-2xl font-medium text-[#231F20]">
                        Your Appointment
                      </h3>
                    </div>
                    <div className="w-10 h-10 rounded-full bg-[#FAF7F2] border border-[#E8DFD5] flex items-center justify-center text-[#B87C76]">
                      <Sparkles className="w-4 h-4" />
                    </div>
                  </div>

                  <div className="space-y-3 text-xs">
                    <div className="rounded-sm bg-[#FAF7F2] border border-[#E8DFD5]/80 p-3.5">
                      <p className="text-[10px] uppercase font-semibold tracking-wider text-[#7A6F6A]">
                        Studio Location
                      </p>
                      <p className="font-semibold text-sm text-[#231F20] mt-0.5">
                        {activeBranch?.name || "Selecting studio..."}
                      </p>
                      {activeBranch?.city && (
                        <p className="text-[11px] text-[#5F5753]">{activeBranch.city}</p>
                      )}
                    </div>

                    <div className="rounded-sm bg-[#FAF7F2] border border-[#E8DFD5]/80 p-3.5">
                      <p className="text-[10px] uppercase font-semibold tracking-wider text-[#7A6F6A]">
                        Selected Treatment
                      </p>
                      {selectedService ? (
                        <div className="mt-1 flex items-start justify-between gap-2">
                          <div>
                            <p className="font-semibold text-sm text-[#231F20]">
                              {selectedService.name}
                            </p>
                            <p className="text-[11px] text-[#5F5753]">
                              {selectedService.duration_min} mins
                            </p>
                          </div>
                          <span className="font-semibold text-sm text-[#231F20]">
                            ₹{selectedService.base_price}
                          </span>
                        </div>
                      ) : (
                        <p className="text-xs text-[#7A6F6A] mt-1 italic">
                          Choose a treatment from the menu
                        </p>
                      )}
                    </div>

                    <div className="rounded-sm bg-[#FAF7F2] border border-[#E8DFD5]/80 p-3.5">
                      <p className="text-[10px] uppercase font-semibold tracking-wider text-[#7A6F6A]">
                        Date, Time &amp; Specialist
                      </p>
                      {selectedSlot ? (
                        <div className="mt-1 space-y-0.5">
                          <p className="font-semibold text-sm text-[#231F20]">
                            {selectedDate} &bull; {selectedSlot.local_start_time}
                          </p>
                          <p className="text-[11px] text-[#8B645E] font-medium">
                            with {selectedSlot.staff_name}
                          </p>
                        </div>
                      ) : (
                        <p className="text-xs text-[#7A6F6A] mt-1 italic">
                          Pick a date &amp; available time slot
                        </p>
                      )}
                    </div>

                    {quote && (
                      <div className="rounded-sm bg-[#FDF1EC] border border-[#EED6CC] p-3.5 space-y-1.5">
                        <div className="flex items-center justify-between text-[#5F5753]">
                          <span>Total Estimate</span>
                          <span className="font-semibold text-[#231F20]">₹{quote.grand_total}</span>
                        </div>
                        {Number(quote.discount_total) > 0 && (
                          <div className="flex items-center justify-between text-emerald-700">
                            <span>Savings</span>
                            <span className="font-semibold">-₹{quote.discount_total}</span>
                          </div>
                        )}
                        <div className="flex items-center justify-between pt-1.5 border-t border-[#EED6CC] font-semibold text-sm text-[#231F20]">
                          <span>Payable Now</span>
                          <span>₹{quote.payable_now ?? quote.advance_required}</span>
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="pt-1 flex items-center gap-2 text-[11px] text-[#5F5753]">
                    <ShieldCheck className="w-4 h-4 text-[#B87C76] shrink-0" />
                    <span>Zero double-booking guarantee with instant confirmation.</span>
                  </div>
                </div>
              </aside>
            )}
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-[#E8DFD5] py-6 mt-12 bg-white text-center text-xs text-[#6E6560]">
        <p>&copy; {new Date().getFullYear()} Salon360. Quiet Luxury Salon Experience.</p>
      </footer>
    </div>
  );
}
