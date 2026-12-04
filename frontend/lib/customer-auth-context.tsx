"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";
const CUSTOMER_TOKEN_STORAGE_KEY = "salon360_customer_token";

export interface CustomerProfile {
  id: string;
  organization_id: string;
  full_name: string;
  phone_e164: string;
  email?: string | null;
  gender?: string | null;
  date_of_birth?: string | null;
  profile_image_url?: string | null;
  referral_code?: string | null;
  whatsapp_opt_in: boolean;
  marketing_opt_in: boolean;
  preferred_branch_id?: string | null;
  allergies_sensitivities?: string | null;
  is_sensitive: boolean;
  wallet_balance: string;
  loyalty_points: number;
  loyalty_tier: string;
  total_bookings: number;
  upcoming_bookings_count: number;
  created_at: string;
}

export interface CustomerCoupon {
  id: string;
  code: string;
  name: string;
  description?: string | null;
  adjustment_type: string;
  adjustment_value: string;
  max_adjustment?: string | null;
  valid_from?: string | null;
  valid_to?: string | null;
  branch_id?: string | null;
}

export interface CustomerRegisterInput {
  full_name: string;
  phone: string;
  email?: string | null;
  password: string;
  branch_id?: string | null;
}

export interface CustomerProfileUpdateInput {
  full_name?: string;
  email?: string | null;
  gender?: string | null;
  date_of_birth?: string | null;
  profile_image_url?: string | null;
  whatsapp_opt_in?: boolean;
  marketing_opt_in?: boolean;
  preferred_branch_id?: string | null;
  allergies_sensitivities?: string | null;
  is_sensitive?: boolean;
}

export interface PasswordResetChallenge {
  message: string;
  challenge_token: string;
  expires_in_seconds: number;
  delivery_channel: string;
  dev_otp?: string | null;
}

interface CustomerAuthContextValue {
  customer: CustomerProfile | null;
  token: string | null;
  isLoading: boolean;
  isAuthModalOpen: boolean;
  authModalTab: "login" | "register" | "forgot";
  authNotice: string | null;
  openAuthModal: (tab?: "login" | "register" | "forgot", redirectTo?: string | null, notice?: string | null) => void;
  closeAuthModal: () => void;
  login: (identifier: string, password: string, branchId?: string | null) => Promise<CustomerProfile>;
  register: (data: CustomerRegisterInput) => Promise<CustomerProfile>;
  requestPasswordReset: (identifier: string, branchId?: string | null) => Promise<PasswordResetChallenge>;
  confirmPasswordReset: (challengeToken: string, otp: string, newPassword: string) => Promise<CustomerProfile>;
  updateProfile: (patch: CustomerProfileUpdateInput) => Promise<CustomerProfile>;
  refreshProfile: () => Promise<CustomerProfile | null>;
  logout: () => Promise<void>;
  getAuthHeaders: () => Record<string, string>;
}

const CustomerAuthContext = createContext<CustomerAuthContextValue | undefined>(undefined);

function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(CUSTOMER_TOKEN_STORAGE_KEY);
}

function setStoredToken(token: string | null) {
  if (typeof window === "undefined") return;
  if (token) {
    localStorage.setItem(CUSTOMER_TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(CUSTOMER_TOKEN_STORAGE_KEY);
  }
}

export function CustomerAuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [customer, setCustomer] = useState<CustomerProfile | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState<boolean>(false);
  const [authModalTab, setAuthModalTab] = useState<"login" | "register" | "forgot">("login");
  const [pendingRedirectUrl, setPendingRedirectUrl] = useState<string | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);

  const refreshProfile = useCallback(async (overrideToken?: string | null): Promise<CustomerProfile | null> => {
    const activeToken = overrideToken !== undefined ? overrideToken : getStoredToken();
    if (!activeToken) {
      setCustomer(null);
      setToken(null);
      return null;
    }

    try {
      const res = await fetch(`${API_BASE_URL}/public/customer/me`, {
        headers: { Authorization: `Bearer ${activeToken}` },
        credentials: "include",
      });
      if (!res.ok) {
        if (res.status === 401) {
          setStoredToken(null);
          setToken(null);
          setCustomer(null);
        }
        return null;
      }
      const profile: CustomerProfile = await res.json();
      setToken(activeToken);
      setCustomer(profile);
      return profile;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function hydrate() {
      setIsLoading(true);
      await refreshProfile();
      if (active) setIsLoading(false);
    }
    hydrate();
    return () => {
      active = false;
    };
  }, [refreshProfile]);

  const openAuthModal = useCallback(
    (tab: "login" | "register" | "forgot" = "login", redirectTo?: string | null, notice?: string | null) => {
      setAuthModalTab(tab);
      setPendingRedirectUrl(redirectTo || null);
      setAuthNotice(notice || null);
      setIsAuthModalOpen(true);
    },
    []
  );

  const closeAuthModal = useCallback(() => {
    setIsAuthModalOpen(false);
    setPendingRedirectUrl(null);
    setAuthNotice(null);
  }, []);

  const completeAuthSession = useCallback(
    (data: { access_token: string; customer: CustomerProfile }): CustomerProfile => {
      setStoredToken(data.access_token);
      setToken(data.access_token);
      setCustomer(data.customer);
      const nextUrl = pendingRedirectUrl;
      setIsAuthModalOpen(false);
      setPendingRedirectUrl(null);
      setAuthNotice(null);
      if (nextUrl) {
        router.push(nextUrl);
      }
      return data.customer;
    },
    [pendingRedirectUrl, router]
  );

  const login = useCallback(
    async (identifier: string, password: string, branchId?: string | null): Promise<CustomerProfile> => {
      const res = await fetch(`${API_BASE_URL}/public/customer/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ identifier, password, branch_id: branchId || null }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.message || err?.detail?.message || "Invalid phone/email or password.");
      }
      const data = await res.json();
      return completeAuthSession(data);
    },
    [completeAuthSession]
  );

  const register = useCallback(
    async (input: CustomerRegisterInput): Promise<CustomerProfile> => {
      const res = await fetch(`${API_BASE_URL}/public/customer/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify(input),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.message || err?.detail?.message || "Unable to create customer account.");
      }
      const data = await res.json();
      return completeAuthSession(data);
    },
    [completeAuthSession]
  );

  const requestPasswordReset = useCallback(
    async (identifier: string, branchId?: string | null): Promise<PasswordResetChallenge> => {
      const res = await fetch(`${API_BASE_URL}/public/customer/forgot-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier, branch_id: branchId || null }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.message || err?.detail?.message || "Unable to start password reset.");
      }
      return await res.json();
    },
    []
  );

  const confirmPasswordReset = useCallback(
    async (challengeToken: string, otp: string, newPassword: string): Promise<CustomerProfile> => {
      const res = await fetch(`${API_BASE_URL}/public/customer/reset-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          challenge_token: challengeToken,
          otp,
          new_password: newPassword,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.message || err?.detail?.message || "Unable to reset password.");
      }
      const data = await res.json();
      return completeAuthSession(data);
    },
    [completeAuthSession]
  );

  const updateProfile = useCallback(
    async (patch: CustomerProfileUpdateInput): Promise<CustomerProfile> => {
      const activeToken = token || getStoredToken();
      if (!activeToken) {
        throw new Error("Please sign in again to update your profile.");
      }
      const res = await fetch(`${API_BASE_URL}/public/customer/me`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${activeToken}`,
        },
        credentials: "include",
        body: JSON.stringify(patch),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        throw new Error(err?.message || err?.detail?.message || "Failed to update profile.");
      }
      const updated: CustomerProfile = await res.json();
      setCustomer(updated);
      return updated;
    },
    [token]
  );

  const logout = useCallback(async () => {
    setStoredToken(null);
    setToken(null);
    setCustomer(null);
    try {
      await fetch(`${API_BASE_URL}/public/customer/logout`, {
        method: "POST",
        credentials: "include",
      });
    } catch {
      // Ignore network errors on logout
    }
  }, []);

  const getAuthHeaders = useCallback((): Record<string, string> => {
    const activeToken = token || getStoredToken();
    return activeToken ? { Authorization: `Bearer ${activeToken}` } : {};
  }, [token]);

  return (
    <CustomerAuthContext.Provider
      value={{
        customer,
        token,
        isLoading,
        isAuthModalOpen,
        authModalTab,
        authNotice,
        openAuthModal,
        closeAuthModal,
        login,
        register,
        requestPasswordReset,
        confirmPasswordReset,
        updateProfile,
        refreshProfile: () => refreshProfile(),
        logout,
        getAuthHeaders,
      }}
    >
      {children}
    </CustomerAuthContext.Provider>
  );
}

export function useCustomerAuth() {
  const ctx = useContext(CustomerAuthContext);
  if (!ctx) {
    throw new Error("useCustomerAuth must be used inside CustomerAuthProvider");
  }
  return ctx;
}
