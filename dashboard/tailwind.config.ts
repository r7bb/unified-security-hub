/** @type {import('tailwindcss').Config} */
const config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./features/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#10222B",
        canvas: "#EDF1F2",
        surface: "#FFFFFF",
        line: "#D5DEE2",
        muted: "#586B74",
        tide: { DEFAULT: "#115E6B", dark: "#0C4752", tint: "#E1EFF1" },
        moss: { DEFAULT: "#1E6B47", tint: "#E2F1E8" },
        signal: { DEFAULT: "#A3262A", tint: "#F9E6E5" },
        sev: {
          critical: "#8C1D40",
          high: "#C2410C",
          medium: "#B7791F",
          low: "#2F6F8F",
          info: "#6B7C85",
        },
      },
      fontFamily: {
        sans: ["var(--font-plex)", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "var(--font-plex)", "sans-serif"],
        mono: ["var(--font-plex-mono)", "ui-monospace", "monospace"],
      },
      maxWidth: {
        console: "72rem",
      },
      boxShadow: {
        panel: "0 1px 2px rgba(16, 34, 43, 0.06)",
        lift: "0 12px 32px -12px rgba(16, 34, 43, 0.35)",
      },
    },
  },
  plugins: [],
};

export default config;
