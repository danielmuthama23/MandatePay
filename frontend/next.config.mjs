/** @type {import('next').NextConfig} */
const apiHost = process.env.MANDATEPAY_API_HOST;

const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    if (!apiHost) return [];

    return [
      {
        source: "/api-proxy/:path*",
        destination: `http://${apiHost}/:path*`,
      },
    ];
  },
};

export default nextConfig;
