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

const ADMIN_CACHE_TTL_MS = 20_000;
const MAX_CACHE_ENTRIES = 250;

const responseCache = new Map<string, CachedHttpEntry>();
const inFlightRequests = new Map<string, Promise<CachedHttpEntry>>();

const EXCLUDED_GET_FRAGMENTS = [
  "/auth/",
  "/export",
  "/health",
  "/ai/assistant/chat",
  "/pricing/quote",
  "/cancellations/evaluate",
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
}

function pruneIfNeeded(): void {
  const now = Date.now();
  responseCache.forEach((entry, key) => {
    if (now - entry.ts >= ADMIN_CACHE_TTL_MS) {
      responseCache.delete(key);
    }
  });
  while (responseCache.size > MAX_CACHE_ENTRIES) {
    const oldestKey = responseCache.keys().next().value;
    if (oldestKey === undefined) break;
    responseCache.delete(oldestKey);
  }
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

  const handleWindowFocus = () => {
    clearAdminCache();
  };

  if (installedRefCount === 1) {
    window.addEventListener("focus", handleWindowFocus);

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
            clearAdminCache();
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
      if (cached && Date.now() - cached.ts < ADMIN_CACHE_TTL_MS) {
        return buildResponse(cached);
      }

      const pending = inFlightRequests.get(cacheKey);
      if (pending) {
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
      try {
        const entry = await reqPromise;
        return buildResponse(entry);
      } finally {
        inFlightRequests.delete(cacheKey);
      }
    };
  }

  return () => {
    installedRefCount = Math.max(0, installedRefCount - 1);
    if (installedRefCount === 0 && originalFetch) {
      window.fetch = originalFetch;
      window.removeEventListener("focus", handleWindowFocus);
    }
  };
}
