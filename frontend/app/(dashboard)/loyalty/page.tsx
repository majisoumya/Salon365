"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useBranch } from "@/lib/branch-context";
import {
  Award,
  Crown,
  Package,
  Gift,
  Save,
  Plus,
  CheckCircle2,
  AlertCircle,
  Search,
  RefreshCw,
  MinusCircle,
  RotateCcw,
  XCircle,
} from "lucide-react";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

interface LoyaltySettings {
  enabled: boolean;
  spend_unit_amount: number;
  points_per_unit: number;
  point_value_inr: string | number;
  min_redeem_points: number;
  max_redeem_percent_of_bill: number;
  points_expiry_days: number;
  referral_enabled: boolean;
  referrer_reward_amount: string | number;
  referee_reward_amount: string | number;
  referral_reward_expiry_days: number;
}

interface CustomerOption {
  id: string;
  full_name: string;
  phone_e164: string;
  referral_code?: string | null;
}

interface MembershipPlan {
  id: string;
  name: string;
  description?: string | null;
  duration_days: number;
  price: string | number;
  discount_percent: string | number;
  is_active: boolean;
}

interface PackagePlan {
  id: string;
  name: string;
  description?: string | null;
  price: string | number;
  total_sessions: number;
  validity_days: number;
  is_active: boolean;
}

interface ReferralItem {
  id: string;
  referrer_name?: string | null;
  referred_name?: string | null;
  referral_code: string;
  status: string;
  reward_amount: string | number;
  referee_reward_amount: string | number;
  created_at: string;
  rewarded_at?: string | null;
}

export default function LoyaltyBenefitsPage() {
  const { token, hasPermission } = useAuth();
  const { activeBranch } = useBranch();

  const canManage = hasPermission("marketing.manage");
  const canRecordPayments = hasPermission("payments.record");
  const canConsumePackages = hasPermission("appointments.write");

  const [activeTab, setActiveTab] = useState<"loyalty" | "memberships" | "packages" | "referrals">("loyalty");
  const [statusMsg, setStatusMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  // Settings & Catalogs
  const [settings, setSettings] = useState<LoyaltySettings | null>(null);
  const [membershipPlans, setMembershipPlans] = useState<MembershipPlan[]>([]);
  const [packagePlans, setPackagePlans] = useState<PackagePlan[]>([]);
  const [referrals, setReferrals] = useState<ReferralItem[]>([]);

  // Customer Context Search
  const [custSearch, setCustSearch] = useState("");
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState<string>("");
  const [custLoyalty, setCustLoyalty] = useState<any>(null);
  const [custMemberships, setCustMemberships] = useState<any[]>([]);
  const [custPackages, setCustPackages] = useState<any[]>([]);
  const [custReferrals, setCustReferrals] = useState<any>(null);

  // Loyalty Forms
  const [redeemPoints, setRedeemPoints] = useState("50");
  const [redeemBill, setRedeemBill] = useState("1000");
  const [redeemReason, setRedeemReason] = useState("Counter checkout redemption");
  const [adjustDelta, setAdjustDelta] = useState("100");
  const [adjustReason, setAdjustReason] = useState("Service recovery goodwill");

  // Plan Create Forms
  const [memName, setMemName] = useState("");
  const [memDuration, setMemDuration] = useState("90");
  const [memPrice, setMemPrice] = useState("1999");
  const [memDiscount, setMemDiscount] = useState("15");
  const [enrollPlanId, setEnrollPlanId] = useState("");

  const [pkgName, setPkgName] = useState("");
  const [pkgSessions, setPkgSessions] = useState("5");
  const [pkgValidity, setPkgValidity] = useState("180");
  const [pkgPrice, setPkgPrice] = useState("4500");
  const [sellPkgPlanId, setSellPkgPlanId] = useState("");

  // Referral Forms
  const [valCode, setValCode] = useState("");
  const [valResult, setValResult] = useState<any>(null);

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

  const loadCore = useCallback(async () => {
    if (!token || !canManage) return;
    const branchParam = activeBranch ? `?branch_id=${activeBranch.id}` : "";
    try {
      const [setRes, memRes, pkgRes, refRes, custRes] = await Promise.all([
        fetch(`${API_BASE_URL}/loyalty/settings${branchParam}`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/membership-plans?include_inactive=true`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/package-plans?include_inactive=true`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/referrals`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers?limit=30`, { headers: { Authorization: `Bearer ${token}` } }),
      ]);
      if (setRes.ok) setSettings(await setRes.json());
      if (memRes.ok) {
        const mData = await memRes.json();
        setMembershipPlans(mData);
        if (!enrollPlanId && mData.length > 0) setEnrollPlanId(mData[0].id);
      }
      if (pkgRes.ok) {
        const pData = await pkgRes.json();
        setPackagePlans(pData);
        if (!sellPkgPlanId && pData.length > 0) setSellPkgPlanId(pData[0].id);
      }
      if (refRes.ok) setReferrals(await refRes.json());
      if (custRes.ok) {
        const cData = await custRes.json();
        setCustomers(cData);
        if (!selectedCustomerId && cData.length > 0) setSelectedCustomerId(cData[0].id);
      }
    } catch {
      setStatusMsg({ type: "error", text: "Failed to load loyalty & benefits configuration." });
    }
  }, [token, canManage, activeBranch, enrollPlanId, sellPkgPlanId, selectedCustomerId]);

  const loadCustomerDetails = useCallback(async (cid: string) => {
    if (!token || !cid) return;
    const branchParam = activeBranch ? `?branch_id=${activeBranch.id}` : "";
    try {
      const [lRes, mRes, pRes, rRes] = await Promise.all([
        fetch(`${API_BASE_URL}/customers/${cid}/loyalty${branchParam}`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers/${cid}/memberships`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers/${cid}/packages`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/customers/${cid}/referrals`, { headers: { Authorization: `Bearer ${token}` } }),
      ]);
      if (lRes.ok) setCustLoyalty(await lRes.json());
      if (mRes.ok) setCustMemberships(await mRes.json());
      if (pRes.ok) setCustPackages(await pRes.json());
      if (rRes.ok) setCustReferrals(await rRes.json());
    } catch {
      // ignore background detail fetch errors
    }
  }, [token, activeBranch]);

  useEffect(() => {
    loadCore();
  }, [loadCore]);

  useEffect(() => {
    if (selectedCustomerId) {
      loadCustomerDetails(selectedCustomerId);
    }
  }, [selectedCustomerId, loadCustomerDetails]);

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !settings) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/loyalty/settings`, {
        method: "PUT",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          ...settings,
          spend_unit_amount: Number(settings.spend_unit_amount),
          points_per_unit: Number(settings.points_per_unit),
          point_value_inr: Number(settings.point_value_inr),
          min_redeem_points: Number(settings.min_redeem_points),
          max_redeem_percent_of_bill: Number(settings.max_redeem_percent_of_bill),
          points_expiry_days: Number(settings.points_expiry_days),
          referrer_reward_amount: Number(settings.referrer_reward_amount),
          referee_reward_amount: Number(settings.referee_reward_amount),
          referral_reward_expiry_days: Number(settings.referral_reward_expiry_days),
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to update loyalty settings."));
      setSettings(await res.json());
      setStatusMsg({ type: "success", text: "Saved loyalty & referral rules." });
      if (selectedCustomerId) await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleRedeemPoints = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedCustomerId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomerId}/loyalty/redeem`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          points: Number(redeemPoints),
          bill_amount: Number(redeemBill),
          branch_id: activeBranch?.id || null,
          reason: redeemReason.trim(),
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Loyalty redemption failed."));
      const data = await res.json();
      setStatusMsg({
        type: "success",
        text: `Redeemed ${data.points_redeemed} pts (₹${data.discount_amount} off). Remaining balance: ${data.remaining_points} pts.`,
      });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleAdjustPoints = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedCustomerId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomerId}/loyalty/adjust`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          points_delta: Number(adjustDelta),
          branch_id: activeBranch?.id || null,
          reason: adjustReason.trim(),
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Points adjustment failed."));
      setStatusMsg({ type: "success", text: "Adjusted customer loyalty balance." });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCreateMembershipPlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !memName.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/membership-plans`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          name: memName.trim(),
          duration_days: Number(memDuration),
          price: Number(memPrice),
          discount_percent: Number(memDiscount),
          is_active: true,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to create membership plan."));
      setMemName("");
      setStatusMsg({ type: "success", text: "Created membership plan." });
      await loadCore();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleEnrollMembership = async () => {
    if (!token || !selectedCustomerId || !enrollPlanId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomerId}/memberships`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ plan_id: enrollPlanId, branch_id: activeBranch?.id || null }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to enroll customer."));
      setStatusMsg({ type: "success", text: "Enrolled customer into membership plan." });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCancelMembership = async (memId: string) => {
    if (!token || !selectedCustomerId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomerId}/memberships/${memId}/cancel`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "Cancelled by salon staff" }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to cancel membership."));
      setStatusMsg({ type: "success", text: "Membership cancelled." });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleCreatePackagePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !pkgName.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/package-plans`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          name: pkgName.trim(),
          total_sessions: Number(pkgSessions),
          validity_days: Number(pkgValidity),
          price: Number(pkgPrice),
          is_active: true,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to create prepaid package plan."));
      setPkgName("");
      setStatusMsg({ type: "success", text: "Created prepaid package plan." });
      await loadCore();
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleSellPackage = async () => {
    if (!token || !selectedCustomerId || !sellPkgPlanId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomerId}/packages`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ plan_id: sellPkgPlanId, branch_id: activeBranch?.id || null }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to sell prepaid package."));
      setStatusMsg({ type: "success", text: "Sold prepaid package to customer." });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleConsumePackage = async (pkgId: string) => {
    if (!token || !selectedCustomerId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/customers/${selectedCustomerId}/packages/${pkgId}/consume`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          sessions: 1,
          branch_id: activeBranch?.id || null,
          reason: "In-salon session consumption",
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to consume package session."));
      setStatusMsg({ type: "success", text: "Consumed 1 prepaid session." });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleReversePackageTx = async (pkgId: string, txId: string) => {
    if (!token || !selectedCustomerId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(
        `${API_BASE_URL}/customers/${selectedCustomerId}/packages/${pkgId}/transactions/${txId}/reverse`,
        {
          method: "POST",
          headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
          body: JSON.stringify({ reason: "Reversal requested by desk" }),
        }
      );
      if (!res.ok) throw new Error(await extractErr(res, "Failed to reverse session consumption."));
      setStatusMsg({ type: "success", text: "Reversed session consumption." });
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleValidateReferral = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !valCode.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    setValResult(null);
    try {
      const res = await fetch(`${API_BASE_URL}/referrals/validate`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          code: valCode.trim(),
          referee_customer_id: selectedCustomerId || null,
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Referral code rejected."));
      setValResult(await res.json());
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const handleRegisterReferral = async () => {
    if (!token || !valCode.trim() || !selectedCustomerId) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/referrals/register`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          branch_id: activeBranch?.id || null,
          code: valCode.trim(),
          referred_customer_id: selectedCustomerId,
          source: "dashboard",
        }),
      });
      if (!res.ok) throw new Error(await extractErr(res, "Failed to attribute referral."));
      setStatusMsg({ type: "success", text: "Attributed referral (reward unlocks on first completed visit)." });
      setValCode("");
      setValResult(null);
      await loadCore();
      await loadCustomerDetails(selectedCustomerId);
    } catch (e: any) {
      setStatusMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const searchCustomers = async (q: string) => {
    setCustSearch(q);
    if (!token) return;
    try {
      const res = await fetch(
        `${API_BASE_URL}/customers?limit=25${q.trim() ? `&search=${encodeURIComponent(q.trim())}` : ""}`,
        { headers: { Authorization: `Bearer ${token}` } }
      );
      if (res.ok) setCustomers(await res.json());
    } catch {
      // ignore
    }
  };

  if (!canManage) {
    return (
      <div className="p-6 rounded-2xl border border-border bg-card text-sm text-muted-foreground">
        You need <code>marketing.manage</code> permission to configure loyalty, memberships, packages, and referrals.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Loyalty, Memberships, Packages & Referrals
          </h1>
          <p className="text-sm text-muted-foreground">
            Configure reward rules, manage prepaid bundles & member privileges, and audit wallet referral payouts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-muted-foreground" />
            <input
              type="text"
              value={custSearch}
              onChange={(e) => searchCustomers(e.target.value)}
              placeholder="Filter customers..."
              className="pl-8 pr-3 py-1.5 rounded-lg border border-border bg-card text-xs"
            />
          </div>
          <select
            value={selectedCustomerId}
            onChange={(e) => setSelectedCustomerId(e.target.value)}
            className="px-3 py-1.5 rounded-lg border border-border bg-card text-xs font-medium max-w-[240px]"
          >
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.full_name} ({c.phone_e164})
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => {
              loadCore();
              if (selectedCustomerId) loadCustomerDetails(selectedCustomerId);
            }}
            className="p-2 rounded-lg border border-border bg-card hover:bg-muted"
            title="Refresh"
          >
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
          { key: "loyalty", label: "Loyalty Points & Rules", icon: Award },
          { key: "memberships", label: "Memberships", icon: Crown },
          { key: "packages", label: "Prepaid Packages", icon: Package },
          { key: "referrals", label: "Referrals", icon: Gift },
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

      {activeTab === "loyalty" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {settings && (
            <form onSubmit={handleSaveSettings} className="p-5 rounded-2xl border border-border bg-card space-y-3 text-xs h-fit">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-sm text-foreground">Earn & Redeem Rules</h3>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={settings.enabled}
                    onChange={(e) => setSettings({ ...settings, enabled: e.target.checked })}
                  />
                  <span>Enabled</span>
                </label>
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">Spend Step (₹)</label>
                  <input
                    type="number"
                    min="1"
                    value={settings.spend_unit_amount}
                    onChange={(e) => setSettings({ ...settings, spend_unit_amount: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">Points / Step</label>
                  <input
                    type="number"
                    min="0"
                    value={settings.points_per_unit}
                    onChange={(e) => setSettings({ ...settings, points_per_unit: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">1 Point Value (₹)</label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={settings.point_value_inr}
                    onChange={(e) => setSettings({ ...settings, point_value_inr: e.target.value })}
                    className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">Min Redeem Pts</label>
                  <input
                    type="number"
                    min="1"
                    value={settings.min_redeem_points}
                    onChange={(e) => setSettings({ ...settings, min_redeem_points: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">Max Bill Cap (%)</label>
                  <input
                    type="number"
                    min="1"
                    max="100"
                    value={settings.max_redeem_percent_of_bill}
                    onChange={(e) => setSettings({ ...settings, max_redeem_percent_of_bill: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">Expiry Days</label>
                  <input
                    type="number"
                    min="0"
                    value={settings.points_expiry_days}
                    onChange={(e) => setSettings({ ...settings, points_expiry_days: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                  />
                </div>
              </div>
              <div className="pt-2 border-t border-border space-y-2">
                <label className="flex items-center justify-between font-semibold text-foreground">
                  <span>Referral Wallet Rewards</span>
                  <input
                    type="checkbox"
                    checked={settings.referral_enabled}
                    onChange={(e) => setSettings({ ...settings, referral_enabled: e.target.checked })}
                  />
                </label>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-[11px] text-muted-foreground mb-1">Referrer (₹)</label>
                    <input
                      type="number"
                      min="0"
                      value={settings.referrer_reward_amount}
                      onChange={(e) => setSettings({ ...settings, referrer_reward_amount: e.target.value })}
                      className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-muted-foreground mb-1">Referee (₹)</label>
                    <input
                      type="number"
                      min="0"
                      value={settings.referee_reward_amount}
                      onChange={(e) => setSettings({ ...settings, referee_reward_amount: e.target.value })}
                      className="w-full px-3 py-1.5 rounded-lg border border-border bg-background"
                    />
                  </div>
                </div>
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full py-2 rounded-xl bg-primary text-primary-foreground font-semibold flex items-center justify-center gap-1.5 disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" /> Save Rules
              </button>
            </form>
          )}

          <div className="lg:col-span-2 space-y-4 text-xs">
            {custLoyalty ? (
              <>
                <div className="p-5 rounded-2xl border border-border bg-card space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-foreground">{custLoyalty.customer_name}</h3>
                      <p className="text-[11px] text-muted-foreground capitalize">Tier: {custLoyalty.tier}</p>
                    </div>
                    <div className="flex gap-3">
                      <div className="px-3 py-1.5 rounded-xl bg-primary/10 text-primary font-bold">
                        {custLoyalty.points_balance} pts (₹{custLoyalty.estimated_monetary_value})
                      </div>
                      <div className="px-3 py-1.5 rounded-xl bg-muted font-semibold">
                        Earned: {custLoyalty.lifetime_earned} • Redeemed: {custLoyalty.lifetime_redeemed}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-border">
                    {canRecordPayments && (
                      <form onSubmit={handleRedeemPoints} className="space-y-2 p-3 rounded-xl bg-muted/40 border border-border">
                        <p className="font-semibold text-foreground">Redeem at Checkout</p>
                        <div className="grid grid-cols-2 gap-2">
                          <input
                            type="number"
                            min="1"
                            value={redeemPoints}
                            onChange={(e) => setRedeemPoints(e.target.value)}
                            placeholder="Points"
                            className="px-2.5 py-1.5 rounded-lg border border-border bg-background"
                          />
                          <input
                            type="number"
                            min="1"
                            value={redeemBill}
                            onChange={(e) => setRedeemBill(e.target.value)}
                            placeholder="Bill ₹"
                            className="px-2.5 py-1.5 rounded-lg border border-border bg-background"
                          />
                        </div>
                        <input
                          type="text"
                          value={redeemReason}
                          onChange={(e) => setRedeemReason(e.target.value)}
                          placeholder="Reason"
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                        />
                        <button
                          type="submit"
                          disabled={busy}
                          className="w-full py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold"
                        >
                          Redeem Points
                        </button>
                      </form>
                    )}

                    <form onSubmit={handleAdjustPoints} className="space-y-2 p-3 rounded-xl bg-muted/40 border border-border">
                      <p className="font-semibold text-foreground">Manual Adjustment (+/-)</p>
                      <input
                        type="number"
                        value={adjustDelta}
                        onChange={(e) => setAdjustDelta(e.target.value)}
                        placeholder="+100 or -50"
                        className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                      />
                      <input
                        type="text"
                        value={adjustReason}
                        onChange={(e) => setAdjustReason(e.target.value)}
                        placeholder="Mandatory audit reason"
                        required
                        className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                      />
                      <button
                        type="submit"
                        disabled={busy}
                        className="w-full py-1.5 rounded-lg border border-border bg-card hover:bg-muted font-semibold"
                      >
                        Apply Adjustment
                      </button>
                    </form>
                  </div>
                </div>

                <div className="p-5 rounded-2xl border border-border bg-card space-y-2">
                  <h4 className="font-semibold text-foreground">Append-Only Loyalty Ledger</h4>
                  {custLoyalty.transactions.length === 0 ? (
                    <p className="text-muted-foreground">No loyalty point transactions yet.</p>
                  ) : (
                    <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
                      {custLoyalty.transactions.map((tx: any) => (
                        <div key={tx.id} className="p-2.5 flex items-center justify-between">
                          <div>
                            <span className="font-semibold uppercase mr-2">{tx.tx_type}</span>
                            <span className="text-muted-foreground">{tx.reason}</span>
                          </div>
                          <span className={`font-bold ${tx.points_delta > 0 ? "text-emerald-700" : "text-red-700"}`}>
                            {tx.points_delta > 0 ? `+${tx.points_delta}` : tx.points_delta} pts
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            ) : (
              <div className="p-6 rounded-2xl border border-border bg-card text-muted-foreground">
                Select a customer to view their loyalty ledger and perform redemptions.
              </div>
            )}
          </div>
        </div>
      )}

      {activeTab === "memberships" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <form onSubmit={handleCreateMembershipPlan} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
            <h3 className="font-semibold text-sm text-foreground">Create Membership Plan</h3>
            <input
              type="text"
              value={memName}
              onChange={(e) => setMemName(e.target.value)}
              placeholder="Gold Club Privilege"
              required
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            />
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Days</label>
                <input
                  type="number"
                  min="1"
                  value={memDuration}
                  onChange={(e) => setMemDuration(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Price (₹)</label>
                <input
                  type="number"
                  min="0"
                  value={memPrice}
                  onChange={(e) => setMemPrice(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Discount %</label>
                <input
                  type="number"
                  min="0"
                  max="100"
                  value={memDiscount}
                  onChange={(e) => setMemDiscount(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
            </div>
            <button type="submit" disabled={busy} className="w-full py-2 rounded-xl bg-primary text-primary-foreground font-semibold flex items-center justify-center gap-1.5">
              <Plus className="w-3.5 h-3.5" /> Create Plan
            </button>
          </form>

          <div className="lg:col-span-2 space-y-4">
            <div className="p-5 rounded-2xl border border-border bg-card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold text-sm text-foreground">Enroll Selected Customer</h3>
                <div className="flex gap-2">
                  <select
                    value={enrollPlanId}
                    onChange={(e) => setEnrollPlanId(e.target.value)}
                    className="px-3 py-1.5 rounded-lg border border-border bg-background"
                  >
                    {membershipPlans.filter((p) => p.is_active).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.discount_percent}% off • {p.duration_days}d • ₹{p.price})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={busy || !selectedCustomerId || !enrollPlanId}
                    onClick={handleEnrollMembership}
                    className="px-3.5 py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold disabled:opacity-50"
                  >
                    Enroll Member
                  </button>
                </div>
              </div>

              <div className="space-y-2">
                {custMemberships.length === 0 ? (
                  <p className="text-muted-foreground">Selected customer has no memberships yet.</p>
                ) : (
                  custMemberships.map((m) => (
                    <div key={m.id} className="p-3 rounded-xl border border-border flex items-center justify-between">
                      <div>
                        <p className="font-semibold text-foreground">
                          {m.plan_name || "Membership"} • {m.discount_percent}% off
                        </p>
                        <p className="text-[11px] text-muted-foreground">
                          Valid: {new Date(m.starts_at).toLocaleDateString()} – {new Date(m.ends_at).toLocaleDateString()} • Status: <strong>{m.status}</strong>
                        </p>
                      </div>
                      {m.status === "active" && (
                        <button
                          type="button"
                          onClick={() => handleCancelMembership(m.id)}
                          className="px-2.5 py-1 rounded-lg border border-red-200 text-red-700 hover:bg-red-50 flex items-center gap-1"
                        >
                          <XCircle className="w-3 h-3" /> Cancel
                        </button>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="p-4 rounded-xl border border-amber-200 bg-amber-50/50 text-amber-900 text-[11px]">
              <strong>Foundation Scope Note:</strong> Active memberships automatically apply their discount percentage inside <code>PricingService.calculate_quote</code>. Automated gateway recurring billing cycles and proration are deferred post-launch.
            </div>
          </div>
        </div>
      )}

      {activeTab === "packages" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <form onSubmit={handleCreatePackagePlan} className="p-5 rounded-2xl border border-border bg-card space-y-3 h-fit">
            <h3 className="font-semibold text-sm text-foreground">Create Prepaid Package Plan</h3>
            <input
              type="text"
              value={pkgName}
              onChange={(e) => setPkgName(e.target.value)}
              placeholder="5x Blowout & Spa Bundle"
              required
              className="w-full px-3 py-2 rounded-lg border border-border bg-background"
            />
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Sessions</label>
                <input
                  type="number"
                  min="1"
                  value={pkgSessions}
                  onChange={(e) => setPkgSessions(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Valid Days</label>
                <input
                  type="number"
                  min="1"
                  value={pkgValidity}
                  onChange={(e) => setPkgValidity(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-0.5">Price (₹)</label>
                <input
                  type="number"
                  min="0"
                  value={pkgPrice}
                  onChange={(e) => setPkgPrice(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                />
              </div>
            </div>
            <button type="submit" disabled={busy} className="w-full py-2 rounded-xl bg-primary text-primary-foreground font-semibold flex items-center justify-center gap-1.5">
              <Plus className="w-3.5 h-3.5" /> Create Package Plan
            </button>
          </form>

          <div className="lg:col-span-2 space-y-4">
            <div className="p-5 rounded-2xl border border-border bg-card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold text-sm text-foreground">Customer Prepaid Packages</h3>
                {canRecordPayments && (
                  <div className="flex gap-2">
                    <select
                      value={sellPkgPlanId}
                      onChange={(e) => setSellPkgPlanId(e.target.value)}
                      className="px-3 py-1.5 rounded-lg border border-border bg-background"
                    >
                      {packagePlans.filter((p) => p.is_active).map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.total_sessions} sessions • ₹{p.price})
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={busy || !selectedCustomerId || !sellPkgPlanId}
                      onClick={handleSellPackage}
                      className="px-3.5 py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold disabled:opacity-50"
                    >
                      Sell Package
                    </button>
                  </div>
                )}
              </div>

              {custPackages.length === 0 ? (
                <p className="text-muted-foreground">Selected customer owns no prepaid packages yet.</p>
              ) : (
                <div className="space-y-3">
                  {custPackages.map((pkg) => (
                    <div key={pkg.id} className="p-3.5 rounded-xl border border-border space-y-2">
                      <div className="flex items-center justify-between">
                        <div>
                          <p className="font-semibold text-foreground">
                            {pkg.plan_name} — {pkg.sessions_remaining}/{pkg.sessions_total} sessions left
                          </p>
                          <p className="text-[11px] text-muted-foreground">
                            Status: <strong>{pkg.status}</strong> • Expires {new Date(pkg.expires_at).toLocaleDateString()}
                          </p>
                        </div>
                        {canConsumePackages && pkg.status === "active" && pkg.sessions_remaining > 0 && (
                          <button
                            type="button"
                            onClick={() => handleConsumePackage(pkg.id)}
                            className="px-3 py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold flex items-center gap-1"
                          >
                            <MinusCircle className="w-3.5 h-3.5" /> Consume 1 Session
                          </button>
                        )}
                      </div>
                      {pkg.transactions?.length > 0 && (
                        <div className="pt-2 border-t border-border space-y-1">
                          {pkg.transactions.map((t: any) => (
                            <div key={t.id} className="flex items-center justify-between text-[11px]">
                              <span>
                                <strong className="uppercase">{t.tx_type}</strong> ({t.sessions_delta > 0 ? `+${t.sessions_delta}` : t.sessions_delta}) — {t.reason}
                              </span>
                              {canRecordPayments && t.tx_type === "consume" && (
                                <button
                                  type="button"
                                  onClick={() => handleReversePackageTx(pkg.id, t.id)}
                                  className="text-primary hover:underline flex items-center gap-1"
                                >
                                  <RotateCcw className="w-3 h-3" /> Reverse
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {activeTab === "referrals" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 text-xs">
          <div className="p-5 rounded-2xl border border-border bg-card space-y-4 h-fit">
            <div>
              <h3 className="font-semibold text-sm text-foreground">Customer Referral Code</h3>
              {custReferrals ? (
                <div className="mt-2 p-3 rounded-xl bg-primary/10 border border-primary/20 space-y-1">
                  <p className="text-base font-bold tracking-wider text-primary">{custReferrals.referral_code}</p>
                  <p className="text-[11px] text-foreground">
                    Referrals: {custReferrals.total_referrals} • Rewarded: {custReferrals.rewarded_count} • Wallet Earned: ₹{custReferrals.total_wallet_rewards_earned}
                  </p>
                </div>
              ) : (
                <p className="text-muted-foreground mt-1">Select a customer to view/generate code.</p>
              )}
            </div>

            <form onSubmit={handleValidateReferral} className="pt-3 border-t border-border space-y-2.5">
              <h4 className="font-semibold text-foreground">Validate & Attribute Referral Code</h4>
              <input
                type="text"
                value={valCode}
                onChange={(e) => setValCode(e.target.value)}
                placeholder="Enter referrer code (e.g. SLN...)"
                className="w-full px-3 py-2 rounded-lg border border-border bg-background uppercase"
              />
              <div className="flex gap-2">
                <button type="submit" disabled={busy} className="flex-1 py-2 rounded-lg border border-border bg-muted font-semibold">
                  Validate
                </button>
                <button
                  type="button"
                  disabled={busy || !valCode.trim() || !selectedCustomerId}
                  onClick={handleRegisterReferral}
                  className="flex-1 py-2 rounded-lg bg-primary text-primary-foreground font-semibold disabled:opacity-50"
                >
                  Attribute Customer
                </button>
              </div>
              {valResult && (
                <div className="p-2.5 rounded-lg border border-border bg-muted/40">
                  <p className="font-semibold">{valResult.valid ? "Valid Code" : "Invalid Code"}</p>
                  <p className="text-[11px] text-muted-foreground">{valResult.message}</p>
                </div>
              )}
            </form>
          </div>

          <div className="lg:col-span-2 p-5 rounded-2xl border border-border bg-card space-y-3">
            <h3 className="font-semibold text-sm text-foreground">Organization Referral Ledger</h3>
            {referrals.length === 0 ? (
              <p className="text-muted-foreground">No referrals attributed yet.</p>
            ) : (
              <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
                {referrals.map((r) => (
                  <div key={r.id} className="p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <p className="font-semibold text-foreground">
                        {r.referrer_name || "Referrer"} → {r.referred_name || "Referee"} ({r.referral_code})
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        Status: <strong className="uppercase">{r.status}</strong> • Created {new Date(r.created_at).toLocaleDateString()}
                      </p>
                    </div>
                    <span className="font-semibold text-emerald-700">
                      {r.status === "rewarded" ? `Paid ₹${r.reward_amount} + ₹${r.referee_reward_amount}` : "Pending 1st Visit"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
