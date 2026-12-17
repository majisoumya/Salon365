import { ApiErrorEnvelope, BranchSummary, PortalRole, UserSummary } from "../types/auth";

export function getApiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";
}

export async function extractApiError(
  res: Response,
  fallback = "Request failed. Please try again."
): Promise<string> {
  const raw = await res.text().catch(() => "");
  if (!raw) return fallback;
  try {
    const data = JSON.parse(raw) as any;
    if (typeof data?.error?.message === "string" && data.error.message) {
      return data.error.message;
    }
    if (typeof data?.detail === "string" && data.detail) {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const msgs = data.detail
        .map((item: any) => {
          if (typeof item === "string") return item;
          if (item && typeof item.msg === "string") {
            const field = Array.isArray(item.loc)
              ? item.loc.filter((p: any) => p !== "body").join(".")
              : "";
            return field ? `${field}: ${item.msg}` : item.msg;
          }
          return null;
        })
        .filter(Boolean);
      if (msgs.length > 0) return msgs.join(" · ");
    }
    if (data?.detail && typeof data.detail === "object" && typeof data.detail.msg === "string") {
      return data.detail.msg;
    }
    if (typeof data?.message === "string" && data.message) {
      return data.message;
    }
  } catch {
    if (raw.length < 180) return raw;
  }
  return fallback;
}

export interface AuthTokenResponse {
  access_token: string;
  expires_in?: number;
  user: UserSummary;
}

export async function loginStaff(
  email: string,
  password: string,
  portal?: PortalRole
): Promise<AuthTokenResponse> {
  const res = await fetch(`${getApiBaseUrl()}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, ...(portal ? { portal } : {}) }),
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Invalid email or password."));
  }
  return (await res.json()) as AuthTokenResponse;
}

export async function fetchCurrentUser(token: string): Promise<UserSummary> {
  const res = await fetch(`${getApiBaseUrl()}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to verify current user session."));
  }
  return (await res.json()) as UserSummary;
}

export async function fetchPermissionVersion(
  token: string
): Promise<{ permission_version: string; is_active: boolean } | null> {
  const res = await fetch(`${getApiBaseUrl()}/auth/permission-version`, {
    headers: { Authorization: `Bearer ${token}` },
    credentials: "include",
  });
  if (!res.ok) return null;
  return res.json();
}

export type RefreshSessionResult =
  | { status: "ok"; data: AuthTokenResponse }
  | { status: "unauthorized" }
  | { status: "network_error" };

const inFlightRefreshMap = new Map<string, Promise<RefreshSessionResult>>();
const recentRefreshSuccessMap = new Map<string, { at: number; result: RefreshSessionResult }>();

export async function refreshStaffSession(
  portal?: PortalRole
): Promise<RefreshSessionResult> {
  const key = portal || "default";
  const recent = recentRefreshSuccessMap.get(key);
  if (recent && Date.now() - recent.at < 2500) {
    return recent.result;
  }
  const existing = inFlightRefreshMap.get(key);
  if (existing) {
    return existing;
  }

  const promise = (async (): Promise<RefreshSessionResult> => {
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(portal ? { portal } : {}),
      });
      if (res.ok) {
        const data = (await res.json()) as AuthTokenResponse;
        const okResult: RefreshSessionResult = { status: "ok", data };
        recentRefreshSuccessMap.set(key, { at: Date.now(), result: okResult });
        return okResult;
      }
      recentRefreshSuccessMap.delete(key);
      if (res.status === 401 || res.status === 403) {
        return { status: "unauthorized" };
      }
      return { status: "network_error" };
    } catch {
      return { status: "network_error" };
    } finally {
      inFlightRefreshMap.delete(key);
    }
  })();

  inFlightRefreshMap.set(key, promise);
  return promise;
}

export async function logoutStaff(portal?: PortalRole): Promise<void> {
  await fetch(`${getApiBaseUrl()}/auth/logout`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(portal ? { portal } : {}),
  }).catch(() => {});
}

export async function requestStaffPasswordReset(email: string): Promise<{
  challenge_token: string;
  dev_otp?: string | null;
}> {
  const res = await fetch(`${getApiBaseUrl()}/auth/forgot-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Unable to send reset code."));
  }
  return res.json();
}

export async function confirmStaffPasswordReset(payload: {
  challenge_token: string;
  otp: string;
  new_password: string;
}): Promise<void> {
  const res = await fetch(`${getApiBaseUrl()}/auth/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to reset password."));
  }
}

export async function fetchAccessibleBranches(
  token: string
): Promise<BranchSummary[]> {
  const res = await fetch(`${getApiBaseUrl()}/branches`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    throw new Error(await extractApiError(res, "Failed to load branches."));
  }
  return (await res.json()) as BranchSummary[];
}

interface CachedPortalEntry {
  ts: number;
  status: number;
  statusText: string;
  contentType: string;
  bodyText: string;
  permissionVersion?: string | null;
}

const PORTAL_CACHE_TTL_MS = 30_000;
const PORTAL_STALE_TTL_MS = 120_000;
const PORTAL_MAX_CACHE_ENTRIES = 250;
const portalGetCache = new Map<string, CachedPortalEntry>();
const portalInFlightGets = new Map<string, Promise<CachedPortalEntry>>();

const PORTAL_CACHE_EXCLUDED_GET = [
  "/auth/",
  "/export",
  "/health",
  "/pricing/quote",
  "/cancellations/evaluate",
  "/availability",
  "/slots",
  "/wallets",
  "/payments/verify",
];

const PORTAL_NON_MUTATING_POST = [
  "/auth/refresh",
  "/pricing/quote",
  "/cancellations/evaluate",
];

export function clearPortalCache(): void {
  portalGetCache.clear();
}

export function createPortalApiClient(
  getToken: () => string | null,
  getBranchId: () => string | null,
  refreshAccessToken?: () => Promise<string | null>,
  onPermissionVersion?: (version: string) => void
) {
  return async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
    const method = (init.method || "GET").toUpperCase();
    const branchId = getBranchId();
    const target = path.startsWith("http") ? path : `${getApiBaseUrl()}${path}`;

    const buildHeaders = (authToken: string | null) => {
      const headers = new Headers(init.headers);
      if (authToken) headers.set("Authorization", `Bearer ${authToken}`);
      if (branchId && !headers.has("X-Branch-ID")) headers.set("X-Branch-ID", branchId);
      if (init.body && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
      }
      return headers;
    };

    const isCacheableGet =
      method === "GET" &&
      !PORTAL_CACHE_EXCLUDED_GET.some((frag) => target.includes(frag));

    const cacheKey = `${branchId || "all"}::${target}`;

    if (isCacheableGet) {
      const cached = portalGetCache.get(cacheKey);
      const age = cached ? Date.now() - cached.ts : Infinity;
      if (cached && age < PORTAL_CACHE_TTL_MS) {
        return new Response(cached.bodyText, {
          status: cached.status,
          statusText: cached.statusText,
          headers: { "Content-Type": cached.contentType },
        });
      }

      const startNetworkLoad = (): Promise<CachedPortalEntry> => {
        const existing = portalInFlightGets.get(cacheKey);
        if (existing) return existing;
        const loadPromise = (async (): Promise<CachedPortalEntry> => {
          let res = await fetch(target, {
            ...init,
            headers: buildHeaders(getToken()),
            credentials: "include",
          });
          if (res.status === 401 && refreshAccessToken) {
            const freshToken = await refreshAccessToken();
            if (freshToken) {
              res = await fetch(target, {
                ...init,
                headers: buildHeaders(freshToken),
                credentials: "include",
              });
            }
          }
          const bodyText = await res.text();
          const entry: CachedPortalEntry = {
            ts: Date.now(),
            status: res.status,
            statusText: res.statusText,
            contentType: res.headers.get("Content-Type") || "application/json",
            bodyText,
            permissionVersion: res.headers.get("X-Permission-Version"),
          };
          if (res.ok) {
            if (portalGetCache.size >= PORTAL_MAX_CACHE_ENTRIES) {
              const firstKey = portalGetCache.keys().next().value;
              if (firstKey) portalGetCache.delete(firstKey);
            }
            portalGetCache.set(cacheKey, entry);
          }
          return entry;
        })().finally(() => {
          portalInFlightGets.delete(cacheKey);
        });
        portalInFlightGets.set(cacheKey, loadPromise);
        return loadPromise;
      };

      if (cached && age < PORTAL_STALE_TTL_MS) {
        void startNetworkLoad().catch(() => {});
        return new Response(cached.bodyText, {
          status: cached.status,
          statusText: cached.statusText,
          headers: { "Content-Type": cached.contentType },
        });
      }

      const entry = await startNetworkLoad();
      if (entry.status >= 200 && entry.status < 300 && entry.permissionVersion && onPermissionVersion) {
        onPermissionVersion(entry.permissionVersion);
      }
      return new Response(entry.bodyText, {
        status: entry.status,
        statusText: entry.statusText,
        headers: { "Content-Type": entry.contentType },
      });
    }

    if (
      method !== "GET" &&
      method !== "HEAD" &&
      !PORTAL_NON_MUTATING_POST.some((frag) => target.includes(frag))
    ) {
      portalGetCache.clear();
    }

    let res = await fetch(target, {
      ...init,
      headers: buildHeaders(getToken()),
      credentials: "include",
    });

    if (res.status === 401 && refreshAccessToken) {
      const freshToken = await refreshAccessToken();
      if (freshToken) {
        res = await fetch(target, {
          ...init,
          headers: buildHeaders(freshToken),
          credentials: "include",
        });
      }
    }

    if (res.ok) {
      const nextVer = res.headers.get("X-Permission-Version");
      if (nextVer && onPermissionVersion) {
        onPermissionVersion(nextVer);
      }
    }
    return res;
  };
}
