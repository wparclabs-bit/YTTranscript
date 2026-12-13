/** @type {import('tailwindcss').Config} */

/**
 * Alpha-aware theme color: `rgb(var(--<token>-rgb) / <alpha-value>)`.
 * The channel variables live in `src/index.css` for both themes, so
 * utilities like `bg-accent/75`, `bg-ink/70` or `border-accent/40` are
 * generated instead of being silently dropped.
 */
const token = (name) => `rgb(var(--${name}-rgb) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        app: token("bg-app"),
        rail: token("bg-rail"),
        surface: token("bg-surface"),
        "surface-elevated": token("bg-surface-elevated"),
        card: token("bg-card"),
        input: token("bg-input"),
        hover: token("bg-hover"),
        ink: token("text-primary"),
        secondary: token("text-secondary"),
        muted: token("text-muted"),
        accent: token("accent"),
        "accent-hover": token("accent-hover"),
        // Intentionally translucent: keep the per-theme base alpha (14% / 10%)
        // and let modifiers scale it, e.g. bg-accent-soft/40.
        "accent-soft":
          "rgb(var(--accent-soft-rgb) / calc(<alpha-value> * var(--accent-soft-alpha)))",
        // Accent *text* steps (Tomato-11 dark / deep Tomato light): solid
        // Tomato-9 fails AA as text on dark surfaces, so text utilities
        // use these tokens while bg-accent keeps the solid step.
        "accent-text": token("accent-text"),
        "accent-text-hover": token("accent-text-hover"),
        success: token("success"),
        warning: token("warning"),
        danger: token("danger"),
        "on-accent": token("text-on-accent"),
      },
      borderColor: {
        subtle: "var(--border-subtle)",
        strong: "var(--border-strong)",
        "border-strong":
          "rgb(var(--border-strong-rgb) / calc(<alpha-value> * var(--border-strong-alpha)))",
      },
      fontFamily: {
        sans: ["Fog Sans", "Host Grotesk", "Carlito", "Segoe UI", "sans-serif"],
        display: ["Doppio One", "Fog Sans", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
        serif: ["Doppio One", "Fog Sans", "sans-serif"],
      },
      borderRadius: {
        card: "12px",
      },
      transitionDuration: {
        DEFAULT: "150ms",
      },
    },
  },
  plugins: [],
};
