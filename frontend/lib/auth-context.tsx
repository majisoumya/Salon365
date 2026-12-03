"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";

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
  if (typeof window !== "undefined" && window.location.hostname === "127.0.0.1") {
    return "http://127.0.0.1:8000/api/v1";
  }
  return "http://localhost:8000/api/v1";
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
let cachedAuthSession: { token: string; user: UserSummary; expiresAt: number } | null = null;
let inFlightRefreshPromise: Promise<RefreshResult | null> | null = null;

async function performDeduplicatedRefresh(): Promise<RefreshResult | null> {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise;
  }

  inFlightRefreshPromise = (async () => {
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      if (!res.ok) {
        cachedAuthSession = null;
        persistSessionExpiry(null);
        return null;
      }
      const data = await res.json();
      const expiresAt = resolveExpiresAtMs(data.access_token, data.expires_in);
      cachedAuthSession = { token: data.access_token, user: data.user, expiresAt };
      persistSessionExpiry(expiresAt);
      return { access_token: data.access_token, user: data.user, expires_at: expiresAt };
    } catch {
      return null;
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
      });
    } catch {
      // Ignore network errors when clearing expired session
    } finally {
      expiringRef.current = false;
    }
  }, [router]);

  // Restore session once on cold load via /auth/refresh cookie (respecting prior expiry)
  useEffect(() => {
    if (cachedAuthSession) {
      if (Date.now() >= cachedAuthSession.expiresAt) {
        expireSession();
        setIsLoading(false);
        return;
      }
      setToken(cachedAuthSession.token);
      setUser(cachedAuthSession.user);
      setExpiresAt(cachedAuthSession.expiresAt);
      setIsLoading(false);
      return;
    }

    if (typeof window !== "undefined") {
      const storedExpRaw = sessionStorage.getItem(SESSION_EXPIRY_STORAGE_KEY);
      if (storedExpRaw && Date.now() >= Number(storedExpRaw)) {
        expireSession();
        setIsLoading(false);
        return;
      }
    }

    let cancelled = false;
    async function restoreSession() {
      const result = await performDeduplicatedRefresh();
      if (cancelled) return;
      if (result) {
        setToken(result.access_token);
        setUser(result.user);
        setExpiresAt(result.expires_at);
      } else {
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
  }, [expireSession]);

  // Automatically expire active session once its configured TTL elapses (including on tab resume)
  useEffect(() => {
    if (!token || !expiresAt) return;

    const remainingMs = expiresAt - Date.now();
    if (remainingMs <= 0) {
      expireSession();
      return;
    }

    const timerId = window.setTimeout(() => {
      expireSession();
    }, remainingMs);

    const handleVisibilityOrFocus = () => {
      if (document.visibilityState === "visible" && Date.now() >= expiresAt) {
        expireSession();
      }
    };
    window.addEventListener("focus", handleVisibilityOrFocus);
    document.addEventListener("visibilitychange", handleVisibilityOrFocus);

    return () => {
      window.clearTimeout(timerId);
      window.removeEventListener("focus", handleVisibilityOrFocus);
      document.removeEventListener("visibilitychange", handleVisibilityOrFocus);
    };
  }, [token, expiresAt, expireSession]);

  // Intercept any 401 Unauthorized API response across the owner portal and require re-login
  useEffect(() => {
    if (typeof window === "undefined" || !token) return;
    const origFetch = window.fetch.bind(window);
    const apiBase = getApiBaseUrl();

    window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const response = await origFetch(input, init);
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (
        response.status === 401 &&
        url.startsWith(apiBase) &&
        !url.includes("/auth/login") &&
        !url.includes("/auth/refresh") &&
        !url.includes("/auth/logout")
      ) {
        expireSession();
      }
      return response;
    };

    return () => {
      window.fetch = origFetch;
    };
  }, [token, expireSession]);

  const login = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/login`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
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

      const nextExpiresAt = resolveExpiresAtMs(data.access_token, data.expires_in);
      cachedAuthSession = { token: data.access_token, user: data.user, expiresAt: nextExpiresAt };
      persistSessionExpiry(nextExpiresAt);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
      }
      setToken(data.access_token);
      setUser(data.user);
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
    persistSessionExpiry(null);
    try {
      await fetch(`${getApiBaseUrl()}/auth/logout`, {
        method: "POST",
        credentials: "include",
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
    const result = await performDeduplicatedRefresh();
    if (result) {
      setToken(result.access_token);
      setUser(result.user);
      setExpiresAt(result.expires_at);
    } else {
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
