import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const SRC_ROOT = new URL("../src/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const css = readFileSync(join(SRC_ROOT, "index.css"), "utf8");

import tailwindConfig from "../tailwind.config.js";

const fontFamily = (
  tailwindConfig as {
    theme: { extend: { fontFamily: Record<string, string[]> } };
  }
).theme.extend.fontFamily;

function sourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sourceFiles(full));
    else if (/\.(ts|tsx)$/.test(entry.name)) out.push(full);
  }
  return out;
}

const ALLOWED_FONT_SIZES = new Set(["11", "12", "13", "14", "16", "20", "26", "42"]);

test("arbitrary text sizes in src stay on the measured typography scale", () => {
  const offenders: string[] = [];
  for (const file of sourceFiles(SRC_ROOT)) {
    const text = readFileSync(file, "utf8");
    for (const match of text.matchAll(/text-\[(\d+(?:\.\d+)?)px\]/g)) {
      if (!ALLOWED_FONT_SIZES.has(match[1])) {
        offenders.push(`${file.split(/[\\/]/).pop()}: text-[${match[1]}px]`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("Doppio One and Fog Sans are declared with font-display swap", () => {
  assert.match(css, /@font-face\s*\{[^}]*font-family:\s*"Doppio One"/s);
  assert.match(css, /@font-face\s*\{[^}]*font-family:\s*"Fog Sans"[^}]*font-style:\s*normal/s);
  assert.match(css, /@font-face\s*\{[^}]*font-family:\s*"Fog Sans"[^}]*font-style:\s*italic/s);
  assert.match(css, /font-family:\s*"Doppio One"[^}]*font-display:\s*swap/s);
  assert.match(css, /font-family:\s*"Fog Sans"[^}]*font-display:\s*swap/s);
});

test("bundled font files exist under src/assets/fonts", () => {
  for (const name of ["DoppioOne-Regular.ttf", "FogSans-Regular.otf", "FogSans-Italic.otf"]) {
    assert.ok(existsSync(join(SRC_ROOT, "assets", "fonts", name)), `missing ${name}`);
  }
});

test("tailwind sans is Fog Sans first and display is Doppio One first", () => {
  assert.equal(fontFamily.sans[0], "Fog Sans");
  assert.equal(fontFamily.display[0], "Doppio One");
  assert.equal(fontFamily.mono[0], "JetBrains Mono");
});

test("no font-serif utility remains in src (display titles use font-display)", () => {
  for (const file of sourceFiles(SRC_ROOT)) {
    const text = readFileSync(file, "utf8");
    assert.ok(!/font-serif/.test(text), `${file} still uses font-serif`);
    assert.ok(
      !/font-display[^"\n]*font-(semibold|bold)/.test(text) &&
        !/font-(semibold|bold)[^"\n]*font-display/.test(text),
      `${file} pairs font-display with a synthetic-bold weight`,
    );
  }
});

test("body default font is Fog Sans", () => {
  assert.match(css, /body\s*\{[^}]*font-family:\s*"Fog Sans"/s);
});
