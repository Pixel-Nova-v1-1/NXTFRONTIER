import type { NextConfig } from "next";
import { PROXY_MAX_UPLOAD_MB } from "./src/lib/upload-limits";

const allowedDevOrigins = process.env.NEXT_ALLOWED_DEV_ORIGINS
  ? process.env.NEXT_ALLOWED_DEV_ORIGINS.split(",").map((s) => s.trim()).filter(Boolean)
  : undefined;

const nextConfig: NextConfig = {
  output: "standalone",
  devIndicators: false,
  ...(allowedDevOrigins && allowedDevOrigins.length > 0 ? { allowedDevOrigins } : {}),
  experimental: {
    proxyClientMaxBodySize: `${PROXY_MAX_UPLOAD_MB}mb`,
    proxyTimeout: 600_000,
  } as NextConfig['experimental'],
  async rewrites() {
    const internalApiUrl = process.env.INTERNAL_API_URL || 'http://localhost:5055'
    return [
      {
        source: '/api/:path*',
        destination: `${internalApiUrl}/api/:path*`,
      },
    ]
  },
};

export default nextConfig;
