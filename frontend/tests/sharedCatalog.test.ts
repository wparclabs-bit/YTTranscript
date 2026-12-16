import test from "node:test";
import assert from "node:assert/strict";

import {
  PROVIDER_TEMPLATES,
  PROVIDER_KINDS,
  MODELS_CATALOG,
  resolveModelCapabilities,
} from "../src/lib/sharedCatalog.ts";

const EXPECTED_TEMPLATE_IDS = [
  "openai-default",
  "nvidia-default",
  "anthropic-default",
  "gemini-default",
  "openrouter-default",
  "ollama-local",
  "custom-openai-compatible",
];

test("providers catalog loads with all 7 templates", () => {
  assert.deepEqual(PROVIDER_KINDS, ["openai_compatible", "anthropic", "gemini"]);
  assert.deepEqual(
    PROVIDER_TEMPLATES.map((t) => t.id),
    EXPECTED_TEMPLATE_IDS,
  );
  for (const template of PROVIDER_TEMPLATES) {
    assert.ok(PROVIDER_KINDS.includes(template.kind), template.id);
    assert.equal(typeof template.requires_key, "boolean", template.id);
    assert.ok(template.base_url.startsWith("http"), template.id);
  }
  const ollama = PROVIDER_TEMPLATES.find((t) => t.id === "ollama-local");
  assert.equal(ollama?.requires_key, false);
});

test("models catalog loads with schema and defaults", () => {
  assert.equal(MODELS_CATALOG.schema_version, 1);
  assert.ok(MODELS_CATALOG.defaults.context_window_tokens > 0);
  assert.ok(MODELS_CATALOG.defaults.max_output_tokens > 0);
  assert.ok(MODELS_CATALOG.defaults.recommended_chunk_chars > 0);
  const ids = MODELS_CATALOG.models.map((m) => m.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const anchor of ["gpt-4o", "gpt-4.1", "gpt-5", "claude-sonnet-4", "gemini-2.5-flash"]) {
    assert.ok(ids.includes(anchor), anchor);
  }
});

test("resolveModelCapabilities parity: exact match", () => {
  const caps = resolveModelCapabilities("gpt-4o", undefined);
  assert.equal(caps.matched, true);
  assert.equal(caps.matchedId, "gpt-4o");
  assert.equal(caps.contextWindowTokens, 128000);
});

test("resolveModelCapabilities parity: provider prefix stripping", () => {
  assert.equal(resolveModelCapabilities("openai/gpt-4o", undefined).matchedId, "gpt-4o");
  assert.equal(
    resolveModelCapabilities("models/gemini-2.5-flash", undefined).matchedId,
    "gemini-2.5-flash",
  );
  assert.equal(
    resolveModelCapabilities("somevendor/qwen2.5-32b", "openai_compatible").matchedId,
    "qwen",
  );
});

test("resolveModelCapabilities parity: longest prefix match", () => {
  assert.equal(
    resolveModelCapabilities("gpt-4o-mini-2024-07-18", undefined).matchedId,
    "gpt-4o-mini",
  );
  assert.equal(
    resolveModelCapabilities("claude-sonnet-4-20250514", "anthropic").matchedId,
    "claude-sonnet-4",
  );
  assert.equal(
    resolveModelCapabilities("llama3.1:8b", "openai_compatible").matchedId,
    "llama",
  );
});

test("resolveModelCapabilities parity: case-insensitive", () => {
  assert.equal(resolveModelCapabilities("GPT-4O", undefined).matchedId, "gpt-4o");
  assert.equal(
    resolveModelCapabilities("Gemini-2.5-Flash", "gemini").matchedId,
    "gemini-2.5-flash",
  );
});

test("resolveModelCapabilities parity: kind filter and unknown fallback", () => {
  const filtered = resolveModelCapabilities("gpt-4o", "anthropic");
  assert.equal(filtered.matched, false);
  assert.equal(filtered.matchedId, null);
  const unknown = resolveModelCapabilities("my-custom-model-9000", undefined);
  assert.equal(unknown.matched, false);
  assert.equal(unknown.contextWindowTokens, MODELS_CATALOG.defaults.context_window_tokens);
  assert.equal(unknown.maxOutputTokens, MODELS_CATALOG.defaults.max_output_tokens);
});
