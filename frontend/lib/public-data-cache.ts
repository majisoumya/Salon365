"use client";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";
const CACHE_TTL_MS = 60_000;
const STALE_MAX_MS = 5 * 60_000;

interface CacheRecord<T> {
  ts: number;
  data: T;
}

const memCache = new Map<string, CacheRecord<any>>();
const inflight = new Map<string, Promise<any>>();

function readStorage<T>(key: string): CacheRecord<T> | null {
  const mem = memCache.get(key);
  if (mem) return mem;
  if (typeof window === "undefined") return null;
  try {
    const raw = sessionStorage.getItem(`s360_pub_cache:${key}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as CacheRecord<T>;
    if (Date.now() - parsed.ts > STALE_MAX_MS) {
      sessionStorage.removeItem(`s360_pub_cache:${key}`);
      return null;
    }
    memCache.set(key, parsed);
    return parsed;
  } catch {
    return null;
  }
}

function writeStorage<T>(key: string, data: T) {
  const rec: CacheRecord<T> = { ts: Date.now(), data };
  memCache.set(key, rec);
  if (typeof window !== "undefined") {
    try {
      sessionStorage.setItem(`s360_pub_cache:${key}`, JSON.stringify(rec));
    } catch {
      // Ignore storage quota errors
    }
  }
}

async function fetchJsonWithSWR<T>(key: string, path: string): Promise<T> {
  const cached = readStorage<T>(key);
  const age = cached ? Date.now() - cached.ts : Infinity;

  const triggerNetwork = () => {
    const existing = inflight.get(key);
    if (existing) return existing as Promise<T>;
    const req = fetch(`${API_BASE_URL}${path}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(`Request failed (${res.status})`);
        const json = (await res.json()) as T;
        writeStorage(key, json);
        return json;
      })
      .finally(() => {
        inflight.delete(key);
      });
    inflight.set(key, req);
    return req;
  };

  if (cached && age < CACHE_TTL_MS) {
    return cached.data;
  }
  if (cached && age < STALE_MAX_MS) {
    triggerNetwork().catch(() => {});
    return cached.data;
  }
  return triggerNetwork();
}

export function fetchPublicBranchesCached<T = any[]>(): Promise<T> {
  return fetchJsonWithSWR<T>("branches", "/public/branches");
}

export function fetchPublicCatalogCached<T = any>(branchId: string): Promise<T> {
  return fetchJsonWithSWR<T>(`catalog:${branchId}`, `/public/branches/${branchId}/catalog`);
}

export function fetchPublicStaffCached<T = any[]>(branchId: string): Promise<T> {
  return fetchJsonWithSWR<T>(`staff:${branchId}`, `/public/branches/${branchId}/staff`);
}
