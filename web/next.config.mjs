import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";
import { fileURLToPath } from "node:url";

/** @type {(phase: string) => import('next').NextConfig} */
export default function config(phase) {
  const development = phase === PHASE_DEVELOPMENT_SERVER;
  return {
    output: "export",
    reactStrictMode: true,
    poweredByHeader: false,
    turbopack: { root: fileURLToPath(new URL(".", import.meta.url)) },
    images: { unoptimized: true },
    ...(development
      ? {
          // Long-running local inference and SSE use backend-owned deadlines.
          experimental: { proxyTimeout: 0 },
          async rewrites() {
            return [
              {
                source: "/api/:path*",
                destination: "http://127.0.0.1:8420/api/:path*",
              },
            ];
          },
        }
      : {}),
  };
}
