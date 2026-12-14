import test from "node:test";
import assert from "node:assert/strict";

import {
  getMetaDemoSourceIds,
  parseAuditLang,
  resolveAuditLanguage,
} from "../src/lib/auditParams.ts";
import type { LibraryItem } from "../src/lib/types.ts";

function item(id: string, sourceType?: LibraryItem["source_type"]): LibraryItem {
  return {
    id,
    title: id,
    channel: "Channel",
    date: "20261214",
    url: "",
    video_id: "",
    transcript_path: null,
    thumbnail_path: null,
    summaries: [],
    updated_at: 1,
    source_type: sourceType,
  };
}

test("?lang= accepts only the supported UI languages", () => {
  assert.equal(parseAuditLang("?lang=id"), "id");
  assert.equal(parseAuditLang("?lang=en"), "en");
  assert.equal(parseAuditLang("?lang=ID"), "id");
  assert.equal(parseAuditLang("?lang=fr"), null);
  assert.equal(parseAuditLang("?lang="), null);
  assert.equal(parseAuditLang("?view=batch"), null);
  assert.equal(parseAuditLang(""), null);
});

test("a valid URL language override wins over the stored hint", () => {
  assert.deepEqual(resolveAuditLanguage("?lang=id", "en"), { lang: "id", fromUrl: true });
  assert.deepEqual(resolveAuditLanguage("?lang=en", "id"), { lang: "en", fromUrl: true });
});

test("invalid or missing ?lang falls back to the stored hint safely", () => {
  assert.deepEqual(resolveAuditLanguage("?lang=xx", "id"), { lang: "id", fromUrl: false });
  assert.deepEqual(resolveAuditLanguage("", "id"), { lang: "id", fromUrl: false });
  assert.deepEqual(resolveAuditLanguage("", "nonsense"), { lang: "en", fromUrl: false });
  assert.deepEqual(resolveAuditLanguage("", null), { lang: "en", fromUrl: false });
});

test("?demo=meta uses the first two eligible non-meta library sources", () => {
  const library = [
    item("incoterms01", "youtube"),
    item("resilient01", "youtube"),
    item("meta-demo001", "meta_summary"),
    item("permit01", "youtube"),
  ];
  assert.deepEqual(getMetaDemoSourceIds(library), ["incoterms01", "resilient01"]);
  assert.deepEqual(getMetaDemoSourceIds([item("meta-demo001", "meta_summary")]), []);
  assert.deepEqual(getMetaDemoSourceIds([item("one"), item("two")]), ["one", "two"]);
});
