import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const SRC_ROOT = new URL("../src/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const read = (rel: string) => readFileSync(join(SRC_ROOT, rel), "utf8");

const ui = read("components/ui.tsx");
const recorder = read("views/LiveRecorderPanel.tsx");
const meetings = read("views/MeetingsMedia.tsx");
const rail = read("components/Rail.tsx");
const newBatch = read("views/NewBatch.tsx");
const settings = read("views/SettingsModal.tsx");
const watchlist = read("views/Watchlist.tsx");

test("Select primitive is Radix-based with truncating value and accent check", () => {
  assert.match(ui, /from "@radix-ui\/react-select"/);
  assert.match(ui, /<span className="min-w-0 flex-1 truncate text-left">/);
  assert.match(ui, /gap-3/);
  assert.match(ui, /data-\[highlighted\]:bg-accent-soft/);
  assert.match(ui, /--radix-select-trigger-width/);
});

test("no native <select> remains in views or components", () => {
  for (const [name, text] of [
    ["ui.tsx", ui],
    ["LiveRecorderPanel", recorder],
    ["MeetingsMedia", meetings],
    ["Rail", rail],
    ["NewBatch", newBatch],
    ["SettingsModal", settings],
  ] as const) {
    assert.ok(!/<select[\s>]/.test(text), `${name} still renders a native <select>`);
  }
});

test("Checkbox primitive is themed (no white native checkbox faces)", () => {
  assert.match(ui, /export function Checkbox/);
  assert.match(ui, /appearance-none/);
  assert.ok(!/type="checkbox"/.test(recorder), "LiveRecorderPanel still uses a native checkbox");
  assert.ok(!/type="checkbox"/.test(watchlist), "Watchlist still uses a native checkbox");
});

test("Modal primitive traps focus and exposes dialog semantics", () => {
  assert.match(ui, /export function Modal/);
  assert.match(ui, /role="dialog"/);
  assert.match(ui, /aria-modal="true"/);
  assert.match(ui, /aria-labelledby/);
  assert.match(ui, /nextTrapIndex/);
});

test("MeetingsMedia header follows the active tab and drops the duplicate switcher", () => {
  // v1.12.0 Wave 2A: heading copy lives in i18n.ts; the contract now pins the
  // localized keys the active-tab heading renders from.
  assert.match(meetings, /meetings\.liveTitle/);
  assert.match(meetings, /meetings\.importTitle/);
  assert.ok(!/>Import File</.test(meetings), "duplicate Import File/Live Recorder switcher remains");
  assert.ok(!/onTabChange\("live"\)/.test(meetings), "header switcher still drives tab changes");
});

test("Live Recorder capture setup uses one-row segmented modes and a unified footer", () => {
  assert.match(recorder, /role="radiogroup"/);
  const testAt = recorder.indexOf('t("recorder.testAudio"');
  const startAt = recorder.indexOf('t("recorder.startRecording")');
  assert.ok(testAt > 0 && startAt > testAt, "Test Audio should precede Start Recording in the footer");
  assert.ok(
    !/sm:grid-cols-3/.test(recorder.slice(recorder.indexOf('role="radiogroup"'), recorder.indexOf('role="radiogroup"') + 2000)),
    "capture modes should not use the tall 3-card grid",
  );
});
