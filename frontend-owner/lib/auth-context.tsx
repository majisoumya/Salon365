"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { clearAdminCache } from "@/lib/admin-cache";

export interface RoleBranchAssignment {
  role: string;
  branch_id?: string | null;
  permissions?: string[];
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  organization_id: string;
  is_active: boolean;
  roles: RoleBranchAssignment[];
  permissions: string[];
}

interface AuthContextType {
  user: UserSummary | null;
  token: string | null;
  isLoading: boolean;
  isOwner: boolean;
  hasPermission: (permissionCode: string, branchId?: string | null) => boolean;
  hasRole: (roleName: string, branchId?: string | null) => boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

function getApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_BASE_URL;
  }
  return "/api/v1";
}

interface RefreshResult {
  access_token: string;
  user: UserSummary;
  expires_at: number;
}

const SESSION_EXPIRY_STORAGE_KEY = "salon360_session_expires_at";
const SESSION_EXPIRED_NOTICE_KEY = "salon360_session_expired";

function resolveExpiresAtMs(accessToken: string, expiresInSec?: number): number {
  const ttlSec = Number(expiresInSec) > 0 ? Number(expiresInSec) : 900;
  let expiresAt = Date.now() + ttlSec * 1000;
  try {
    const parts = accessToken.split(".");
    if (parts.length === 3) {
      const payload = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
      if (typeof payload?.exp === "number" && payload.exp > 0) {
        expiresAt = Math.min(expiresAt, payload.exp * 1000);
      }
    }
  } catch {
    // Fallback to expires_in TTL when JWT parsing fails
  }
  return expiresAt;
}

function persistSessionExpiry(expiresAt: number | null) {
  if (typeof window === "undefined") return;
  if (expiresAt === null) {
    sessionStorage.removeItem(SESSION_EXPIRY_STORAGE_KEY);
  } else {
    sessionStorage.setItem(SESSION_EXPIRY_STORAGE_KEY, String(expiresAt));
  }
}

// Preserves authenticated session across Next.js route-group transitions ((auth) -> (dashboard))
// and deduplicates concurrent React StrictMode /auth/refresh calls against single-use rotation.
type RefreshAttemptResult =
  | { status: "ok"; data: RefreshResult }
  | { status: "unauthorized" }
  | { status: "network_error" };

let cachedAuthSession: { token: string; user: UserSummary; expiresAt: number } | null = null;
let inFlightRefreshPromise: Promise<RefreshAttemptResult> | null = null;

async function performDeduplicatedRefresh(): Promise<RefreshAttemptResult> {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise;
  }

  inFlightRefreshPromise = (async (): Promise<RefreshAttemptResult> => {
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ portal: "owner" }),
      });
      if (!res.ok) {
        if (res.status === 401 || res.status === 403) {
          cachedAuthSession = null;
          persistSessionExpiry(null);
          return { status: "unauthorized" };
        }
        return { status: "network_error" };
      }
      const data = await res.json();
      const expiresAt = resolveExpiresAtMs(data.access_token, data.expires_in);
      cachedAuthSession = { token: data.access_token, user: data.user, expiresAt };
      persistSessionExpiry(expiresAt);
      return {
        status: "ok",
        data: { access_token: data.access_token, user: data.user, expires_at: expiresAt },
      };
    } catch {
      return { status: "network_error" };
    } finally {
      inFlightRefreshPromise = null;
    }
  })();

  return inFlightRefreshPromise;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserSummary | null>(() => cachedAuthSession?.user ?? null);
  const [token, setToken] = useState<string | null>(() => cachedAuthSession?.token ?? null);
  const [expiresAt, setExpiresAt] = useState<number | null>(() => cachedAuthSession?.expiresAt ?? null);
  const [isLoading, setIsLoading] = useState<boolean>(() => cachedAuthSession === null);
  const router = useRouter();
  const expiringRef = React.useRef(false);

  const expireSession = useCallback(async () => {
    if (expiringRef.current) return;
    expiringRef.current = true;
    cachedAuthSession = null;
    inFlightRefreshPromise = null;
    clearAdminCache();
    persistSessionExpiry(null);
    if (typeof window !== "undefined") {
      sessionStorage.setItem(SESSION_EXPIRED_NOTICE_KEY, "1");
    }
    setUser(null);
    setToken(null);
    setExpiresAt(null);
    router.replace("/login?expired=1");
    try {
      await fetch(`${getApiBaseUrl()}/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ portal: "owner" }),
      });
    } catch {
      // Ignore network errors when clearing expired session
    } finally {
      expiringRef.current = false;
    }
  }, [router]);

  const renewSession = useCallback(async (): Promise<string | null> => {
    const attempt = await performDeduplicatedRefresh();
    if (attempt.status === "ok") {
      setToken(attempt.data.access_token);
      setUser(attempt.data.user);
      setExpiresAt(attempt.data.expires_at);
      return attempt.data.access_token;
    }
    if (attempt.status === "unauthorized") {
      await expireSession();
    }
    return null;
  }, [expireSession]);

  // Restore session once on cold load via persistent HttpOnly /auth/refresh cookie
  useEffect(() => {
    if (cachedAuthSession && Date.now() < cachedAuthSession.expiresAt - 60_000) {
      setToken(cachedAuthSession.token);
      setUser(cachedAuthSession.user);
      setExpiresAt(cachedAuthSession.expiresAt);
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    async function restoreSession() {
      const attempt = await performDeduplicatedRefresh();
      if (cancelled) return;
      if (attempt.status === "ok") {
        setToken(attempt.data.access_token);
        setUser(attempt.data.user);
        setExpiresAt(attempt.data.expires_at);
      } else if (attempt.status === "unauthorized") {
        setUser(null);
        setToken(null);
        setExpiresAt(null);
      }
      setIsLoading(false);
    }

    restoreSession();
    return () => {
      cancelled = true;
    };
  }, []);

  // Proactively renew short-lived access token before expiration (and on tab resume)
  useEffect(() => {
    if (!token || !expiresAt) return;

    const refreshLeadMs = 60_000;
    const delayMs = Math.max(5_000, expiresAt - Date.now() - refreshLeadMs);

    const timerId = window.setTimeout(() => {
      renewSession();
    }, delayMs);

    const handleVisibilityOrFocus = () => {
      if (document.visibilityState === "visible" && Date.now() >= expiresAt - refreshLeadMs) {
        renewSession();
      }
    };
    window.addEventListener("focus", handleVisibilityOrFocus);
    document.addEventListener("visibilitychange", handleVisibilityOrFocus);

    return () => {
      window.clearTimeout(timerId);
      window.removeEventListener("focus", handleVisibilityOrFocus);
      document.removeEventListener("visibilitychange", handleVisibilityOrFocus);
    };
  }, [token, expiresAt, renewSession]);

  // Intercept 401 responses: attempt silent refresh + retry once before expiring session
  useEffect(() => {
    if (typeof window === "undefined" || !token) return;
    const origFetch = window.fetch.bind(window);
    const apiBase = getApiBaseUrl();

    window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      let response = await origFetch(input, init);
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (
        response.status === 401 &&
        url.startsWith(apiBase) &&
        !url.includes("/auth/login") &&
        !url.includes("/auth/refresh") &&
        !url.includes("/auth/logout")
      ) {
        const freshToken = await renewSession();
        if (freshToken) {
          const retryHeaders = new Headers(init?.headers);
          retryHeaders.set("Authorization", `Bearer ${freshToken}`);
          response = await origFetch(input, { ...init, headers: retryHeaders });
        }
      }
      return response;
    };

    return () => {
      window.fetch = origFetch;
    };
  }, [token, renewSession]);

  const login = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/login`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password, portal: "owner" }),
      });

      const data = await res.json().catch(() => null);
      if (!res.ok || !data) {
        const errorMsg =
          data?.error?.message ||
          data?.detail ||
          (res.status >= 500
            ? "Server is restarting or temporarily unavailable. Please try again in a moment."
            : "Failed to sign in. Please verify your credentials.");
        throw new Error(errorMsg);
      }

      // Fetch verified user profile, active status, branches, and effective permissions from backend
      let verifiedUser: UserSummary = data.user;
      const meRes = await fetch(`${getApiBaseUrl()}/auth/me`, {
        headers: { Authorization: `Bearer ${data.access_token}` },
        credentials: "include",
      });
      if (meRes.ok) {
        verifiedUser = await meRes.json();
      }
      const userIsOwner =
        verifiedUser.permissions.includes("*") ||
        verifiedUser.roles.some((r) => r.role === "owner");
      if (!verifiedUser.is_active || !userIsOwner) {
        await fetch(`${getApiBaseUrl()}/auth/logout`, {
          method: "POST",
          credentials: "include",
        }).catch(() => {});
        throw new Error("Access denied: Owner role required for the Owner Portal.");
      }

      const nextExpiresAt = resolveExpiresAtMs(data.access_token, data.expires_in);
      cachedAuthSession = { token: data.access_token, user: verifiedUser, expiresAt: nextExpiresAt };
      persistSessionExpiry(nextExpiresAt);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
      }
      setToken(data.access_token);
      setUser(verifiedUser);
      setExpiresAt(nextExpiresAt);
      router.push("/dashboard");
    } finally {
      setIsLoading(false);
    }
  };

  const logout = async () => {
    setIsLoading(true);
    cachedAuthSession = null;
    inFlightRefreshPromise = null;
    clearAdminCache();
    persistSessionExpiry(null);
    try {
      await fetch(`${getApiBaseUrl()}/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ portal: "owner" }),
      });
    } catch {
      // Ignore network errors on logout
    } finally {
      setUser(null);
      setToken(null);
      setExpiresAt(null);
      setIsLoading(false);
      router.push("/login");
    }
  };

  const refresh = async () => {
    const attempt = await performDeduplicatedRefresh();
    if (attempt.status === "ok") {
      setToken(attempt.data.access_token);
      setUser(attempt.data.user);
      setExpiresAt(attempt.data.expires_at);
    } else if (attempt.status === "unauthorized") {
      cachedAuthSession = null;
      persistSessionExpiry(null);
      setUser(null);
      setToken(null);
      setExpiresAt(null);
    }
  };

  const isOwner = Boolean(
    user && (user.permissions.includes("*") || user.roles.some((r) => r.role === "owner"))
  );

  const hasRole = useCallback(
    (roleName: string, branchId?: string | null): boolean => {
      if (!user) return false;
      return user.roles.some((r) => {
        if (r.role.toLowerCase() !== roleName.toLowerCase()) return false;
        if (!branchId || !r.branch_id) return true;
        return r.branch_id === branchId;
      });
    },
    [user]
  );

  const hasPermission = useCallback(
    (permissionCode: string, branchId?: string | null): boolean => {
      if (!user) return false;
      // Owner wildcard access
      if (user.permissions.includes("*")) return true;
      if (user.roles.some((r) => r.role === "owner" && (!r.branch_id || r.branch_id === branchId))) {
        return true;
      }

      if (branchId) {
        return user.roles.some((r) => {
          if (r.branch_id && r.branch_id !== branchId) return false;
          return r.permissions?.includes(permissionCode) || false;
        });
      }

      return user.permissions.includes(permissionCode);
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isLoading,
        isOwner,
        hasPermission,
        hasRole,
        login,
        logout,
        refresh,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
