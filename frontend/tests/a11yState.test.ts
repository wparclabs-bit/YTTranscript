import test from "node:test";
import assert from "node:assert/strict";

import { nextTrapIndex } from "../src/lib/a11yState.ts";

test("Tab moves forward and wraps at the end", () => {
  assert.equal(nextTrapIndex(0, 3, false), 1);
  assert.equal(nextTrapIndex(2, 3, false), 0);
});

test("Shift+Tab moves backward and wraps at the start", () => {
  assert.equal(nextTrapIndex(2, 3, true), 1);
  assert.equal(nextTrapIndex(0, 3, true), 2);
});

test("unknown current focus lands on first (or last with Shift)", () => {
  assert.equal(nextTrapIndex(-1, 4, false), 0);
  assert.equal(nextTrapIndex(-1, 4, true), 3);
  assert.equal(nextTrapIndex(99, 4, false), 0);
});

test("empty dialog has no trap target", () => {
  assert.equal(nextTrapIndex(0, 0, false), -1);
});
