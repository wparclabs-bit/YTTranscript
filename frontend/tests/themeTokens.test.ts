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
