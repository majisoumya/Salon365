"use client";

import { BranchSummary } from "@/components/landing/types";

const GEO_CACHE_PREFIX = "s360_branch_geo:";

interface Coords {
  lat: number;
  lng: number;
}

function haversineKm(a: Coords, b: Coords): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const R = 6371;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const s1 = Math.sin(dLat / 2);
  const s2 = Math.sin(dLng / 2);
  const q =
    s1 * s1 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * s2 * s2;
  return 2 * R * Math.atan2(Math.sqrt(q), Math.sqrt(1 - q));
}

async function geocodeBranch(branch: BranchSummary): Promise<Coords | null> {
  const cacheKey = `${GEO_CACHE_PREFIX}${branch.id}:${branch.address}:${branch.city}`;
  try {
    const cached = sessionStorage.getItem(cacheKey);
    if (cached) {
      const parsed = JSON.parse(cached) as Coords;
      if (typeof parsed.lat === "number" && typeof parsed.lng === "number") {
        return parsed;
      }
    }
  } catch {
    // ignore storage error
  }

  const queries = [
    `${branch.address}, ${branch.city}`,
    branch.city,
  ].filter(Boolean);

  for (const q of queries) {
    try {
      const res = await fetch(
        `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&q=${encodeURIComponent(q)}`,
        { headers: { Accept: "application/json" } }
      );
      if (!res.ok) continue;
      const items = (await res.json()) as Array<{ lat?: string; lon?: string }>;
      if (Array.isArray(items) && items[0]?.lat && items[0]?.lon) {
        const coords: Coords = {
          lat: parseFloat(items[0].lat),
          lng: parseFloat(items[0].lon),
        };
        if (!Number.isNaN(coords.lat) && !Number.isNaN(coords.lng)) {
          try {
            sessionStorage.setItem(cacheKey, JSON.stringify(coords));
          } catch {
            // ignore
          }
          return coords;
        }
      }
    } catch {
      // ignore network error
    }
  }
  return null;
}

async function reverseGeocodeCityTokens(userCoords: Coords): Promise<string[]> {
  try {
    const res = await fetch(
      `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${userCoords.lat}&lon=${userCoords.lng}`,
      { headers: { Accept: "application/json" } }
    );
    if (!res.ok) return [];
    const data = (await res.json()) as {
      address?: Record<string, string>;
      display_name?: string;
    };
    const addr = data.address || {};
    return [
      addr.city,
      addr.town,
      addr.village,
      addr.suburb,
      addr.city_district,
      addr.state_district,
      addr.state,
    ]
      .filter((v): v is string => Boolean(v))
      .map((v) => v.toLowerCase());
  } catch {
    return [];
  }
}

export async function findNearestBranch(
  branches: BranchSummary[],
  userCoords: Coords
): Promise<{ branch: BranchSummary; distanceKm?: number } | null> {
  if (!branches.length) return null;
  if (branches.length === 1) return { branch: branches[0] };

  // 1. Try coordinate distance via Nominatim forward geocoding
  const geocoded = await Promise.all(
    branches.map(async (b) => ({
      branch: b,
      coords: await geocodeBranch(b),
    }))
  );

  const valid = geocoded.filter(
    (item): item is { branch: BranchSummary; coords: Coords } =>
      item.coords !== null
  );

  if (valid.length > 0) {
    let best = valid[0];
    let bestDist = haversineKm(userCoords, best.coords);
    for (let i = 1; i < valid.length; i++) {
      const dist = haversineKm(userCoords, valid[i].coords);
      if (dist < bestDist) {
        best = valid[i];
        bestDist = dist;
      }
    }
    return { branch: best.branch, distanceKm: Math.round(bestDist * 10) / 10 };
  }

  // 2. Fallback: reverse geocode user's city/locality and match branch city/address
  const tokens = await reverseGeocodeCityTokens(userCoords);
  if (tokens.length > 0) {
    let bestBranch = branches[0];
    let bestScore = -1;
    for (const b of branches) {
      const hay = `${b.city} ${b.address} ${b.name}`.toLowerCase();
      let score = 0;
      for (const tok of tokens) {
        if (b.city.toLowerCase() === tok) score += 10;
        else if (hay.includes(tok)) score += 3;
      }
      if (score > bestScore) {
        bestScore = score;
        bestBranch = b;
      }
    }
    if (bestScore > 0) {
      return { branch: bestBranch };
    }
  }

  return { branch: branches[0] };
}
