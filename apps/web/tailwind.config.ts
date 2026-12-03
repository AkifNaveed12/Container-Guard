import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "var(--cg-canvas)",
        surface: "var(--cg-surface)",
        elevated: "var(--cg-elevated)",
        border: "var(--cg-border)",
        ink: "var(--cg-ink)",
        muted: "var(--cg-muted)",
        accent: "var(--cg-accent)",
        critical: "var(--cg-critical)",
        high: "var(--cg-high)",
        medium: "var(--cg-medium)",
        low: "var(--cg-low)",
        healthy: "var(--cg-healthy)",
      },
      fontFamily: {
        sans: [
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Monaco",
          "Consolas",
          "Liberation Mono",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
