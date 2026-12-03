import type { NextConfig } from "next";

const backend = (process.env.ARTWORKIQ_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const config: NextConfig = {
  distDir: process.env.ARTWORKIQ_NEXT_DIST_DIR || ".next",
  poweredByHeader: false,
  devIndicators: false,
  agentRules: false,
  experimental: { proxyClientMaxBodySize: "70mb" },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default config;
