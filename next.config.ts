import type { NextConfig } from "next";

// All /api/* requests go to the Python backend (FastAPI):
// - in development, to the local uvicorn server on port 8000;
// - on Vercel, to the Python function api/index.py (which sees the original path).
const nextConfig: NextConfig = {
  // Do not write AGENTS.md files into the project during `next dev`.
  agentRules: false,
  experimental: { agentUpgrade: false },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination:
          process.env.NODE_ENV === "development"
            ? "http://127.0.0.1:8000/api/:path*"
            : "/api/",
      },
    ];
  },
};

export default nextConfig;
