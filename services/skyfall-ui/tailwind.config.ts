import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-inter)", "Inter", "sans-serif"],
        mono: ["var(--font-jetbrains)", "JetBrains Mono", "monospace"],
      },
      colors: {
        cyber: {
          bg: "#020617",
          panel: "#0e1929",
          panelSoft: "#152235",
          green: "#22c55e",
          red: "#ef4444",
          blue: "#3b82f6",
          text: "#e5e7eb",
          muted: "#a8bbd0",
          border: "#2c4060",
        },
      },
      boxShadow: {
        glowGreen: "0 0 0 1px rgba(34,197,94,0.25), 0 0 35px rgba(34,197,94,0.12)",
        glowBlue: "0 0 0 1px rgba(59,130,246,0.25), 0 0 35px rgba(59,130,246,0.10)",
        glass: "0 8px 30px rgba(2, 6, 23, 0.45)",
      },
      borderRadius: {
        xl: "0.9rem",
      },
      keyframes: {
        pulseSoft: {
          "0%, 100%": { opacity: "0.65" },
          "50%": { opacity: "1" },
        },
        "scroll-left": {
          "0%": { transform: "translateX(0)" },
          "100%": { transform: "translateX(-50%)" },
        },
        "scroll-right": {
          "0%": { transform: "translateX(-50%)" },
          "100%": { transform: "translateX(0)" },
        },
      },
      animation: {
        pulseSoft: "pulseSoft 2s ease-in-out infinite",
        "scroll-left": "scroll-left 35s linear infinite",
        "scroll-right": "scroll-right 35s linear infinite",
      },
    },
  },
  plugins: [],
};

export default config;
