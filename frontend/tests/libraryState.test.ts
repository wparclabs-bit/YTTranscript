import test from "node:test";
import assert from "node:assert/strict";

import {
  resolveSelectionAfterLibraryChange,
  validateRenameTitle,
} from "../src/lib/libraryState.ts";

test("validateRenameTitle trims and accepts a normal title", () => {
  const result = validateRenameTitle("  Alpha Renamed  ");
  assert.equal(result.ok, true);
  assert.equal(result.title, "Alpha Renamed");
  assert.equal(result.reason, null);
});

test("validateRenameTitle rejects empty and whitespace-only titles", () => {
  assert.equal(validateRenameTitle("").ok, false);
  const blank = validateRenameTitle("   ");
  assert.equal(blank.ok, false);
  assert.match(String(blank.reason), /empty/i);
});

test("validateRenameTitle rejects path separators and control characters", () => {
  assert.equal(validateRenameTitle("Bad/Title").ok, false);
  assert.equal(validateRenameTitle("Bad\\Title").ok, false);
  assert.equal(validateRenameTitle("Bad\u0001Title").ok, false);
  assert.equal(validateRenameTitle("../Escape").ok, false);
});

test("validateRenameTitle rejects over-long titles", () => {
  assert.equal(validateRenameTitle("x".repeat(201)).ok, false);
  assert.equal(validateRenameTitle("x".repeat(200)).ok, true);
});

test("post-delete selection falls back to the first remaining item", () => {
  const items = [{ id: "b" }, { id: "c" }];
  // "a" was just deleted, so the current selection no longer exists.
  assert.equal(resolveSelectionAfterLibraryChange(items, "a"), "b");
});

test("post-delete selection is null when the library is empty", () => {
  assert.equal(resolveSelectionAfterLibraryChange([], "a"), null);
});

test("selection keeps the current item when it still exists", () => {
  const items = [{ id: "a" }, { id: "b" }];
  assert.equal(resolveSelectionAfterLibraryChange(items, "b"), "b");
});

test("rename follow-up selects the renamed item by its new id", () => {
  const items = [{ id: "path-new" }, { id: "other" }];
  assert.equal(
    resolveSelectionAfterLibraryChange(items, "path-old", "path-new"),
    "path-new",
  );
});

test("rename follow-up ignores a preferred id that is not present", () => {
  const items = [{ id: "a" }, { id: "b" }];
  assert.equal(resolveSelectionAfterLibraryChange(items, "b", "gone"), "b");
});
