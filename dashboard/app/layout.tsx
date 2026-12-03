import type { Metadata } from "next";
import localFont from "next/font/local";
import type { ReactNode } from "react";

import "./globals.css";

// Self-hosted (see app/fonts/README.md): next/font/google fetches at build time and the image build broke when
// Google Fonts started serving file URLs without an extension (D28).
const sans = localFont({
  src: [
    { path: "./fonts/plex-sans-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/plex-sans-500.woff2", weight: "500", style: "normal" },
    { path: "./fonts/plex-sans-600.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-plex",
});

const display = localFont({
  src: [
    { path: "./fonts/bricolage-600.woff2", weight: "600", style: "normal" },
    { path: "./fonts/bricolage-700.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-display",
});

const mono = localFont({
  src: [
    { path: "./fonts/plex-mono-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/plex-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-plex-mono",
});

export const metadata: Metadata = {
  title: "Unified Security Hub",
  description: "Scan source code and owned APIs, then track each finding until it is fixed.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className={`${sans.variable} ${display.variable} ${mono.variable} font-sans antialiased`}>{children}</body>
    </html>
  );
}
