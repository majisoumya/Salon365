"use client";

/**
 * Lightweight client-side in-memory response cache and in-flight deduplicator
 * for Admin Dashboard GET requests.
 *
 * - Eliminates duplicate concurrent fetches and repeat WAN round-trips when
 *   switching between sidebar sections (e.g., Overview -> Appointments -> Customers).
 * - Automatically invalidates on any mutating admin request (POST/PUT/PATCH/DELETE),
 *   on branch switch, on logout, or when returning focus to the browser tab.
 */

interface CachedHttpEntry {
  ts: number;
  status: number;
  statusText: string;
  contentType: string;
  bodyText: string;
}

const ADMIN_CACHE_TTL_MS = 60_000;
const ADMIN_STALE_TTL_MS = 300_000;
const MAX_CACHE_ENTRIES = 350;

const responseCache = new Map<string, CachedHttpEntry>();
const inFlightRequests = new Map<string, Promise<CachedHttpEntry>>();
const prefetchedSectionsAt = new Map<string, number>();

const EXCLUDED_GET_FRAGMENTS = [
  "/auth/",
  "/export",
  "/health",
  "/ai/assistant/chat",
  "/pricing/quote",
  "/cancellations/evaluate",
  "/availability",
  "/slots",
  "/wallets",
];

const NON_MUTATING_POST_FRAGMENTS = [
  "/auth/refresh",
  "/pricing/quote",
  "/cancellations/evaluate",
  "/referrals/validate",
  "/segments/preview",
];

let originalFetch: typeof window.fetch | null = null;
let installedRefCount = 0;

export function clearAdminCache(): void {
  responseCache.clear();
  prefetchedSectionsAt.clear();
}

export function prefetchSectionData(
  href: string,
  apiBaseUrl: string,
  token: string | null,
  branchId?: string | null
): void {
  if (typeof window === "undefined" || !token) return;
  const bid = branchId || "";
  const dedupeKey = `${bid}::${href}`;
  const lastAt = prefetchedSectionsAt.get(dedupeKey) || 0;
  if (Date.now() - lastAt < 15_000) return;
  prefetchedSectionsAt.set(dedupeKey, Date.now());

  const base = apiBaseUrl.replace(/\/+$/, "");
  const urls: string[] = [];

  switch (href) {
    case "/dashboard":
      urls.push(`${base}/dashboard/summary${bid ? `?branch_id=${bid}` : ""}`);
      break;
    case "/branches":
      if (bid) {
        urls.push(`${base}/branches/${bid}/settings`, `${base}/cancellations/policy?branch_id=${bid}`);
      }
      break;
    case "/appointments":
      if (bid) {
        urls.push(
          `${base}/branches/${bid}/staff`,
          `${base}/branches/${bid}/services`,
          `${base}/customers?limit=100`,
          `${base}/appointments?branch_id=${bid}&limit=150`
        );
      }
      break;
    case "/customers":
      urls.push(`${base}/customers?limit=100`, `${base}/staff?limit=100`);
      break;
    case "/services":
      urls.push(
        `${base}/service-categories`,
        `${base}/services`,
        ...(bid ? [`${base}/branches/${bid}/services`, `${base}/pricing/rules?branch_id=${bid}`] : [`${base}/pricing/rules`])
      );
      break;
    case "/staff":
      if (bid) {
        urls.push(`${base}/branches/${bid}/staff`, `${base}/branches/${bid}/services`);
      }
      break;
    case "/commissions":
      urls.push(
        `${base}/commission-rules${bid ? `?branch_id=${bid}&include_inactive=true` : "?include_inactive=true"}`,
        `${base}/commissions${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/commissions/summary${bid ? `?branch_id=${bid}` : ""}`
      );
      if (bid) urls.push(`${base}/branches/${bid}/staff`, `${base}/services`);
      break;
    case "/payments":
      if (bid) urls.push(`${base}/payments?branch_id=${bid}&limit=100`);
      break;
    case "/wallets":
      urls.push(
        `${base}/wallets/liability?expiring_within_days=14`,
        `${base}/cancellations/history${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/customers?limit=100`
      );
      break;
    case "/inventory":
      if (bid) {
        urls.push(
          `${base}/branches/${bid}/products`,
          `${base}/branches/${bid}/inventory/alerts?include_resolved=true`,
          `${base}/branches/${bid}/services`
        );
      }
      break;
    case "/marketing":
      urls.push(
        `${base}/marketing/retention-rules${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/marketing/segments${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/marketing/campaigns${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/marketing/pricing-rules${bid ? `?branch_id=${bid}` : ""}`
      );
      break;
    case "/inbox":
      if (bid) {
        urls.push(
          `${base}/whatsapp/status`,
          `${base}/branches/${bid}/conversations?limit=50`,
          `${base}/notifications?branch_id=${bid}&limit=60`
        );
      }
      break;
    case "/loyalty":
      urls.push(
        `${base}/loyalty/settings${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/membership-plans?include_inactive=true`,
        `${base}/package-plans?include_inactive=true`,
        `${base}/referrals`,
        `${base}/customers?limit=30`
      );
      break;
    case "/reports":
      urls.push(
        `${base}/reports/overview${bid ? `?branch_id=${bid}` : ""}`,
        `${base}/reports/wallet-liability${bid ? `?branch_id=${bid}` : ""}`
      );
      break;
    case "/roles":
      urls.push(`${base}/roles`, `${base}/permissions`, `${base}/users`);
      break;
    default:
      break;
  }

  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    ...(bid ? { "X-Branch-ID": bid } : {}),
  };

  urls.forEach((url) => {
    window.fetch(url, { headers }).catch(() => {});
  });
}

function pruneIfNeeded(): void {
  const now = Date.now();
  responseCache.forEach((entry, key) => {
    if (now - entry.ts >= ADMIN_STALE_TTL_MS) {
      responseCache.delete(key);
    }
  });
  while (responseCache.size > MAX_CACHE_ENTRIES) {
    const oldestKey = responseCache.keys().next().value;
    if (oldestKey === undefined) break;
    responseCache.delete(oldestKey);
  }
}

export function invalidateAdminCacheByUrl(mutatedUrl: string): void {
  const patterns: string[] = [];
  if (mutatedUrl.includes("/appointments")) {
    patterns.push("/appointments", "/dashboard/summary", "/reports");
  } else if (mutatedUrl.includes("/customers")) {
    patterns.push("/customers", "/wallets", "/dashboard/summary");
  } else if (mutatedUrl.includes("/staff")) {
    patterns.push("/staff", "/appointments");
  } else if (mutatedUrl.includes("/services") || mutatedUrl.includes("/service-categories") || mutatedUrl.includes("/pricing")) {
    patterns.push("/services", "/service-categories", "/pricing", "/appointments");
  } else if (mutatedUrl.includes("/payments")) {
    patterns.push("/payments", "/appointments", "/dashboard/summary", "/reports");
  } else if (mutatedUrl.includes("/branches") || mutatedUrl.includes("/cancellations")) {
    patterns.push("/branches", "/cancellations", "/dashboard/summary");
  } else if (mutatedUrl.includes("/roles") || mutatedUrl.includes("/users")) {
    patterns.push("/roles", "/permissions", "/users");
  } else {
    clearAdminCache();
    return;
  }

  responseCache.forEach((_, key) => {
    if (patterns.some((p) => key.includes(p))) {
      responseCache.delete(key);
    }
  });
  prefetchedSectionsAt.clear();
}

function buildResponse(entry: CachedHttpEntry): Response {
  return new Response(entry.bodyText, {
    status: entry.status,
    statusText: entry.statusText,
    headers: { "Content-Type": entry.contentType || "application/json" },
  });
}

export function installAdminFetchCache(apiBaseUrl: string): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }

  installedRefCount += 1;
  if (!originalFetch) {
    originalFetch = window.fetch.bind(window);
  }
  const baseFetch = originalFetch;

  const normalizedBase = apiBaseUrl.replace(/\/+$/, "");

  if (installedRefCount === 1) {
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const urlStr =
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.toString()
            : input.url;

      const isAdminApiCall =
        urlStr.startsWith(normalizedBase + "/") ||
        urlStr.includes("/api/v1/");

      if (!isAdminApiCall) {
        return baseFetch(input, init);
      }

      const method = (
        init?.method ||
        (typeof input !== "string" && !(input instanceof URL) ? input.method : "GET")
      ).toUpperCase();

      if (method !== "GET") {
        try {
          return await baseFetch(input, init);
        } finally {
          const isReadLikePost = NON_MUTATING_POST_FRAGMENTS.some((frag) =>
            urlStr.includes(frag)
          );
          if (!isReadLikePost) {
            invalidateAdminCacheByUrl(urlStr);
          }
        }
      }

      if (init?.cache === "no-store" || EXCLUDED_GET_FRAGMENTS.some((frag) => urlStr.includes(frag))) {
        return baseFetch(input, init);
      }

      const headers = new Headers(
        init?.headers ||
          (typeof input !== "string" && !(input instanceof URL) ? input.headers : undefined)
      );
      const branchScope = headers.get("X-Branch-ID") || "";
      const hasAuth = headers.get("Authorization") ? "auth" : "anon";
      const cacheKey = `${hasAuth}::${branchScope}::${urlStr}`;

      const cached = responseCache.get(cacheKey);
      const age = cached ? Date.now() - cached.ts : Infinity;
      if (cached && age < ADMIN_CACHE_TTL_MS) {
        return buildResponse(cached);
      }

      const pending = inFlightRequests.get(cacheKey);
      if (pending) {
        if (cached && age < ADMIN_STALE_TTL_MS) {
          return buildResponse(cached);
        }
        const entry = await pending;
        return buildResponse(entry);
      }

      const reqPromise = (async (): Promise<CachedHttpEntry> => {
        const res = await baseFetch(input, init);
        const contentType = res.headers.get("Content-Type") || "application/json";
        const bodyText = await res.text();
        const entry: CachedHttpEntry = {
          ts: Date.now(),
          status: res.status,
          statusText: res.statusText,
          contentType,
          bodyText,
        };
        if (res.ok && res.status === 200 && contentType.includes("application/json")) {
          pruneIfNeeded();
          responseCache.set(cacheKey, entry);
        }
        return entry;
      })();

      inFlightRequests.set(cacheKey, reqPromise);
      reqPromise.finally(() => {
        inFlightRequests.delete(cacheKey);
      });

      // Stale-While-Revalidate: serve cached snapshot immediately while refreshing in background
      if (cached && age < ADMIN_STALE_TTL_MS) {
        reqPromise.catch(() => {});
        return buildResponse(cached);
      }

      const entry = await reqPromise;
      return buildResponse(entry);
    };
  }

  return () => {
    installedRefCount = Math.max(0, installedRefCount - 1);
    if (installedRefCount === 0 && originalFetch) {
      window.fetch = originalFetch;
    }
  };
}
