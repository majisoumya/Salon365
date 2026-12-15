import path from "path";
import { fileURLToPath } from "url";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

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
    experimental: {
      proxyTimeout: 120_000,
      optimizePackageImports: ["lucide-react"],
    },
    transpilePackages: ["@salon360/portal-shared"],
    typescript: {
      ignoreBuildErrors: true,
    },
    webpack(config) {
      config.resolve.symlinks = false;
      config.resolve.modules = [
        ...(config.resolve.modules || ["node_modules"]),
        path.resolve(__dirname, "node_modules"),
      ];
      return config;
    },
    async rewrites() {
      return [
        {
          source: "/api/v1/:path*",
          destination: `${apiInternalOrigin}/api/v1/:path*`,
        },
      ];
    },
  };
}
