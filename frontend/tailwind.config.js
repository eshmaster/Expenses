/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        // Inter everywhere; tabular numerals applied via the `.tabular-nums`
        // utility (defined in index.css) for aligned money columns.
        sans: ["Inter", "system-ui", "sans-serif"],
      },
      colors: {
        // Light "fintech" palette. Single green accent (Wise-style); red/green
        // reserved strictly for money direction.
        canvas: "#f6f8fa", // very-light-grey app background
        card: "#ffffff",
        accent: {
          DEFAULT: "#16a34a",
          hover: "#15803d",
          soft: "#dcfce7",
        },
        money: {
          out: "#dc2626", // outgoing
          in: "#16a34a", // incoming
        },
      },
      borderRadius: {
        card: "14px",
      },
      boxShadow: {
        card: "0 1px 3px rgba(16,24,40,0.06), 0 1px 2px rgba(16,24,40,0.04)",
      },
    },
  },
  plugins: [],
};
