import type { NextConfig } from "next";

const API = process.env.API_ORIGIN ?? "http://localhost:8000";

// The browser only ever talks to this Next.js server. /api and /media are
// passed through to FastAPI, so cookies stay same-origin and no CORS is needed.
const nextConfig: NextConfig = {
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API}/api/:path*` },
      { source: "/media/:path*", destination: `${API}/media/:path*` },
    ];
  },
};

export default nextConfig;
