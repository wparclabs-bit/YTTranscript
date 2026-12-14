import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import tailwindConfig from "../tailwind.config.js";

const CSS_PATH = new URL("../src/index.css", import.meta.url);
const css = readFileSync(CSS_PATH, "utf8");

function themeBlock(selector: string): string {
  const escaped = selector
    .replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    .replace(/\s+/g, "\\s*");
  const match = css.match(new RegExp(`${escaped}\\s*\\{([\\s\\S]*?)\\}`));
  assert.ok(match, `theme block not found: ${selector}`);
  return match![1];
}

const darkBlock = themeBlock(':root,\n:root[data-theme="dark"]');
const lightBlock = themeBlock(':root[data-theme="light"]');

const colors = (tailwindConfig as { theme: { extend: { colors: Record<string, string> } } })
  .theme.extend.colors;

function rgbFrom(block: string, name: string): [number, number, number] {
  const match = block.match(new RegExp(`${name}:\\s*(\\d{1,3})\\s+(\\d{1,3})\\s+(\\d{1,3})\\s*;`));
  assert.ok(match, `missing ${name} in theme block`);
  return [Number(match![1]), Number(match![2]), Number(match![3])];
}

function luminance([r, g, b]: [number, number, number]): number {
  const channel = (value: number) => {
    const v = value / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function contrast(a: [number, number, number], b: [number, number, number]): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

function composite(
  fg: [number, number, number],
  bg: [number, number, number],
  alpha: number,
): [number, number, number] {
  return [0, 1, 2].map((i) => Math.round(fg[i] * alpha + bg[i] * (1 - alpha))) as [
    number,
    number,
    number,
  ];
}

const LITERAL = new Set(["transparent", "current", "inherit"]);
/** Tokens that are intentionally translucent keep their base alpha in the config. */
const TRANSLUCENT = new Set(["accent-soft"]);

test("every custom Tailwind color is alpha-aware via rgb(var(--*-rgb) / <alpha-value>)", () => {
  const names = Object.keys(colors);
  assert.ok(names.length >= 15, `expected the full palette, got ${names.length}`);
  for (const [name, value] of Object.entries(colors)) {
    if (LITERAL.has(value)) continue;
    if (TRANSLUCENT.has(name)) {
      assert.match(
        value,
        /^rgb\(var\(--[a-z0-9-]+-rgb\) \/ calc\(<alpha-value> \* var\(--[a-z0-9-]+\)\)\)$/,
        `${name} must keep its translucent base alpha through calc(<alpha-value> * alpha)`,
      );
      continue;
    }
    assert.match(
      value,
      /^rgb\(var\(--[a-z0-9-]+-rgb\) \/ <alpha-value>\)$/,
      `${name} must use the alpha-aware rgb(var(--*-rgb) / <alpha-value>) syntax`,
    );
  }
});

test("muted text and warning text meet WCAG AA 4.5:1 in both themes", () => {
  for (const [theme, block] of [
    ["dark", darkBlock],
    ["light", lightBlock],
  ] as const) {
    const muted = rgbFrom(block, "--text-muted-rgb");
    const app = rgbFrom(block, "--bg-app-rgb");
    const surface = rgbFrom(block, "--bg-surface-rgb");
    assert.ok(
      contrast(muted, app) >= 4.5,
      `${theme} muted/app contrast ${contrast(muted, app).toFixed(2)} < 4.5`,
    );
    assert.ok(
      contrast(muted, surface) >= 4.5,
      `${theme} muted/surface contrast ${contrast(muted, surface).toFixed(2)} < 4.5`,
    );
  }
  const lightWarning = rgbFrom(lightBlock, "--warning-rgb");
  const lightSurface = rgbFrom(lightBlock, "--bg-surface-rgb");
  const warningTint = composite(lightWarning, lightSurface, 0.1);
  assert.ok(
    contrast(lightWarning, warningTint) >= 4.5,
    `light warning/tint contrast ${contrast(lightWarning, warningTint).toFixed(2)} < 4.5`,
  );
});

test("every referenced --*-rgb channel variable is defined as R G B in both themes", () => {
  for (const value of Object.values(colors)) {
    if (LITERAL.has(value)) continue;
    const referenced = value.match(/var\(--([a-z0-9-]+)\)/)?.[1];
    assert.ok(referenced, `no CSS variable in ${value}`);
    const varName = referenced!.replace(/-rgb$/, "");
    const rgbVar = `--${varName}-rgb`;
    for (const [theme, block] of [
      ["dark", darkBlock],
      ["light", lightBlock],
    ] as const) {
      const match = block.match(
        new RegExp(`${rgbVar}:\\s*(\\d{1,3})\\s+(\\d{1,3})\\s+(\\d{1,3})\\s*;`),
      );
      assert.ok(match, `${theme} theme is missing ${rgbVar}: R G B`);
      for (const channel of match!.slice(1)) {
        const number = Number(channel);
        assert.ok(number >= 0 && number <= 255, `${rgbVar} channel out of range: ${channel}`);
      }
      // The legacy custom property stays for direct CSS consumers.
      assert.match(block, new RegExp(`--${varName}:`), `${theme} theme lost --${varName}`);
    }
  }
});

// --- Radix Colors v3 dark palette (Mauve Dark + Tomato, v1.12.0) ----------
// Solid Tomato-9 fails AA as *text* on dark surfaces, so accent text uses
// the dedicated accent-text tokens (Tomato-11 dark / deep Tomato light)
// while bg-accent keeps the solid step with dark on-accent button text.
const DARK_SURFACES = [
  "--bg-app-rgb",
  "--bg-rail-rgb",
  "--bg-input-rgb",
  "--bg-surface-rgb",
  "--bg-card-rgb",
  "--bg-hover-rgb",
  "--bg-surface-elevated-rgb",
] as const;

function assertContrast(
  fg: [number, number, number],
  bg: [number, number, number],
  label: string,
) {
  const ratio = contrast(fg, bg);
  assert.ok(ratio >= 4.5, `${label} contrast ${ratio.toFixed(2)} < 4.5`);
}

test("dark primary/secondary/muted text meets WCAG AA 4.5:1 on every dark surface", () => {
  for (const textVar of ["--text-primary-rgb", "--text-secondary-rgb", "--text-muted-rgb"]) {
    const fg = rgbFrom(darkBlock, textVar);
    for (const surfaceVar of DARK_SURFACES) {
      assertContrast(fg, rgbFrom(darkBlock, surfaceVar), `dark ${textVar} on ${surfaceVar}`);
    }
  }
});

test("dark accent text meets WCAG AA 4.5:1 on dark surfaces and accent-soft tints", () => {
  const accentText = rgbFrom(darkBlock, "--accent-text-rgb");
  const accentTextHover = rgbFrom(darkBlock, "--accent-text-hover-rgb");
  const accent = rgbFrom(darkBlock, "--accent-rgb");
  const softAlphaMatch = darkBlock.match(/--accent-soft-alpha:\s*([\d.]+)\s*;/);
  assert.ok(softAlphaMatch, "dark theme is missing --accent-soft-alpha");
  const softAlpha = Number(softAlphaMatch![1]);
  for (const surfaceVar of DARK_SURFACES) {
    assertContrast(accentText, rgbFrom(darkBlock, surfaceVar), `dark accent-text on ${surfaceVar}`);
  }
  for (const surfaceVar of ["--bg-surface-rgb", "--bg-surface-elevated-rgb"] as const) {
    const tint = composite(accent, rgbFrom(darkBlock, surfaceVar), softAlpha);
    assertContrast(accentText, tint, `dark accent-text on accent-soft tint over ${surfaceVar}`);
  }
  for (const surfaceVar of ["--bg-surface-rgb", "--bg-surface-elevated-rgb"] as const) {
    assertContrast(
      accentTextHover,
      rgbFrom(darkBlock, surfaceVar),
      `dark accent-text-hover on ${surfaceVar}`,
    );
  }
});

test("accent button text (on-accent on solid accent) meets WCAG AA 4.5:1", () => {
  // Dark: dark Mauve-1 text on Tomato-9 / Tomato-10 hover.
  const darkOnAccent = rgbFrom(darkBlock, "--text-on-accent-rgb");
  assertContrast(darkOnAccent, rgbFrom(darkBlock, "--accent-rgb"), "dark on-accent on accent");
  assertContrast(
    darkOnAccent,
    rgbFrom(darkBlock, "--accent-hover-rgb"),
    "dark on-accent on accent-hover",
  );
  // Light: on-accent text on the light solid accent (resting state).
  const lightOnAccent = rgbFrom(lightBlock, "--text-on-accent-rgb");
  assertContrast(lightOnAccent, rgbFrom(lightBlock, "--accent-rgb"), "light on-accent on accent");
  assertContrast(
    lightOnAccent,
    rgbFrom(lightBlock, "--accent-hover-rgb"),
    "light on-accent on accent-hover",
  );
});

test("focus outline token (accent-text) meets WCAG AA 4.5:1 on app and surface in both themes", () => {
  for (const [theme, block] of [
    ["dark", darkBlock],
    ["light", lightBlock],
  ] as const) {
    const focus = rgbFrom(block, "--accent-text-rgb");
    assertContrast(focus, rgbFrom(block, "--bg-app-rgb"), `${theme} accent-text on bg-app`);
    assertContrast(focus, rgbFrom(block, "--bg-surface-rgb"), `${theme} accent-text on bg-surface`);
  }
});
