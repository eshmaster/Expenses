/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"] },
      colors: {
        canvas: "#f6f8f7",
        // One accent: actions, and money coming in. 5:1 on white (WCAG AA).
        accent: { DEFAULT: "#15803d", hover: "#166534", soft: "#dcfce7" },
        // Only for real problems: over budget, errors, deleting. Ordinary
        // spending is plain ink, otherwise every row looks like an alarm.
        danger: { DEFAULT: "#b91c1c", soft: "#fef2f2" },
      },
      borderRadius: { card: "16px" },
      boxShadow: { card: "0 1px 2px rgba(15,23,42,0.05)" },
    },
  },
  plugins: [],
};
