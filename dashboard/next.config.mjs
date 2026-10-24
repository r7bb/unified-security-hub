import { dirname } from "path";
import { fileURLToPath } from "url";

const dashboardRoot = dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  outputFileTracingRoot: dashboardRoot,
};

export default nextConfig;
