/** @type {import('next').NextConfig} */
const nextConfig = {
  // Let a trailing slash reach middleware.ts unchanged: Next.js's own 308 would
  // turn /flows/<product>/<flow>/ into the canonical flow address. Middleware
  // re-implements the slash-less 308 for every other path (UXP-591-1-iii).
  skipTrailingSlashRedirect: true,
  // A link must not reuse a page the client router still holds: Next's default
  // keeps a dynamic one for 30 s and restarts that on each reuse, so old runs
  // would pass as current. Back and Forward are handled by FreshRead.
  experimental: { staleTimes: { dynamic: 0 } },
};

export default nextConfig;
