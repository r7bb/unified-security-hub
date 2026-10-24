/** @type {import('tailwindcss').Config} */
const config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./features/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#13232C",
        paper: "#E7EEF0",
        foam: "#F7FAFA",
        tide: "#1B5560",
        signal: "#8E2F2A",
        moss: "#1F6A45",
        line: "#C9D5DA",
        muted: "#5C6E76",
      },
      fontFamily: {
        sans: ["var(--font-plex)", "sans-serif"],
        mono: ["var(--font-plex-mono)", "ui-monospace", "monospace"],
      },
      maxWidth: {
        console: "68rem",
      },
    },
  },
  plugins: [],
};

export default config;
