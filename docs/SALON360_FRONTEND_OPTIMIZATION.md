# Salon360 — Frontend Optimization Summary (All Five Portals)

| Portal | Optimization Applied / Verified | Shared Footprint |
| --- | --- | --- |
| Customer Website (`frontend`) | Verified `public-data-cache.ts` + `optimizePackageImports: ["lucide-react"]`; `/` `111 kB`, `/book` `123 kB` | `87.3 kB` |
| Owner Portal (`frontend-owner`) | `admin-cache.ts` 60s GET cache + section prefetching; excluded `/availability`, `/slots`, `/wallets` from stale GET cache; upgraded AI Assistant to SSE streaming | `87.3 kB` |
| Branch Manager (`frontend-branch-manager`) | Shared `@salon360/portal-shared` 25s GET cache + in-flight deduplication; excluded `/availability`, `/slots`, `/wallets`, `/payments/verify` | `87.3 kB` |
| Receptionist (`frontend-receptionist`) | Shared `@salon360/portal-shared` 25s GET cache + in-flight deduplication; excluded `/availability`, `/slots`, `/wallets`, `/payments/verify` | `87.3 kB` |
| Stylist (`frontend-stylist`) | Shared `@salon360/portal-shared` 25s GET cache + in-flight deduplication; excluded `/availability`, `/slots`, `/wallets`, `/payments/verify` | `87.3 kB` |
