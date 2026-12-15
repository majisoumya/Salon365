import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";

const apiInternalOrigin = (
  process.env.API_INTERNAL_URL ||
  process.env.BACKEND_URL ||
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");

/** @type {(phase: string) => import('next').NextConfig} */
export default function createNextConfig(phase) {
  return {
    distDir: phase === PHASE_DEVELOPMENT_SERVER ? ".next-dev" : ".next",
    reactStrictMode: false,
    output: "standalone",
    poweredByHeader: false,
    images: {
      unoptimized: true,
    },
    experimental: {
      proxyTimeout: 120_000,
      optimizePackageImports: ["lucide-react"],
    },
    async rewrites() {
      return [
        {
          source: "/api/v1/:path*",
          destination: `${apiInternalOrigin}/api/v1/:path*`,
        },
      ];
    },
    async headers() {
      return [
        {
          source: "/:path*",
          headers: [
            {
              key: "X-Frame-Options",
              value: "DENY",
            },
            {
              key: "X-Content-Type-Options",
              value: "nosniff",
            },
            {
              key: "Referrer-Policy",
              value: "strict-origin-when-cross-origin",
            },
          ],
        },
      ];
    },
  };
}
