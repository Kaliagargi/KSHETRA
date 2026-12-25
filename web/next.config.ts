import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  // Every page is for one person, so nothing is stored by the server or by CloudFront.
  images: { unoptimized: true },
};

export default config;
