import test from "node:test";
import assert from "node:assert/strict";

import {
  WHISPER_MODEL_CATALOG,
  WHISPER_VARIANTS,
  activeModelItem,
  canStartWhisperAction,
  deleteButtonLabel,
  firstMissingReason,
  formatWhisperSize,
  isCudaVariant,
  isWhisperActionBusy,
  isWhisperModelValue,
  modelFileForId,
  modelItemFor,
  normalizeSttModelForProvider,
  readinessItems,
  toggleDeleteArm,
  whisperVariantInfo,
  whisperVariantWarning,
} from "../src/views/settingsWhisperLocal.ts";
import type { WhisperStatusPayload } from "../src/lib/types.ts";

function status(overrides: Partial<WhisperStatusPayload> = {}): WhisperStatusPayload {
  return {
    hardware: {
      cpu_threads: 8,
      gpu_name: null,
      driver_version: null,
      cuda_version: null,
      nvidia_smi: false,
      recommended_variant: "blas",
    },
    binary: { available: true, variant: "blas", path: "bin/whisper/whisper-cli.exe", version: "b5907", manifest: {} },
    models: WHISPER_MODEL_CATALOG.map((entry) => ({
      id: entry.id,
      file: entry.file,
      size: entry.sizeBytes,
      sha256: "0".repeat(64),
      url: `https://huggingface.co/ggerganov/whisper.cpp/resolve/main/${entry.file}`,
      downloaded: entry.id === "small",
      path: `data/models/whisper/${entry.file}`,
      size_bytes: entry.id === "small" ? entry.sizeBytes : 0,
    })),
    readiness: { ready: true, binary: true, model: true, ffmpeg: true },
    active_model: "ggml-small.bin",
    active_variant: "blas",
    ...overrides,
  };
}

test("variant catalog shows transparent sizes and warns only for CUDA", () => {
  const byId = Object.fromEntries(WHISPER_VARIANTS.map((entry) => [entry.id, entry]));
  assert.equal(byId.blas.sizeLabel, "~21 MB");
  assert.equal(byId.cpu.sizeLabel, "~9 MB");
  assert.equal(byId.cuda12.sizeLabel, "~702 MB");
  assert.equal(byId.cuda11.sizeLabel, "~731 MB");
  assert.equal(byId.blas.bytes, 21955392);
  assert.equal(byId.cuda12.bytes, 735571214);
  assert.equal(whisperVariantWarning("blas"), null);
  assert.equal(whisperVariantWarning("cpu"), null);
  assert.match(whisperVariantWarning("cuda12") ?? "", /702 MB/);
  assert.match(whisperVariantWarning("cuda11") ?? "", /731 MB/);
  assert.equal(isCudaVariant("cuda12"), true);
  assert.equal(isCudaVariant("blas"), false);
  assert.equal(whisperVariantInfo("blas").label, "OpenBLAS CPU");
  assert.equal(whisperVariantInfo("nope").id, "cpu");
});

test("model catalog lists the five pinned GGML models in order", () => {
  assert.deepEqual(
    WHISPER_MODEL_CATALOG.map((entry) => entry.id),
    ["tiny", "base", "small", "large-v3-turbo-q5_0", "medium"],
  );
  assert.equal(WHISPER_MODEL_CATALOG[2].file, "ggml-small.bin");
  assert.equal(WHISPER_MODEL_CATALOG[4].sizeBytes, 1533763059);
});

test("formatWhisperSize renders MB/GB and an em dash for missing sizes", () => {
  assert.equal(formatWhisperSize(77691713), "78 MB");
  assert.equal(formatWhisperSize(487601967), "488 MB");
  assert.equal(formatWhisperSize(1533763059), "1.5 GB");
  assert.equal(formatWhisperSize(0), "—");
  assert.equal(formatWhisperSize(null), "—");
  assert.equal(formatWhisperSize(undefined), "—");
});

test("modelFileForId canonicalizes ids and filenames, rejects the rest", () => {
  assert.equal(modelFileForId("small"), "ggml-small.bin");
  assert.equal(modelFileForId("ggml-tiny.bin"), "ggml-tiny.bin");
  assert.equal(modelFileForId("ggml-large-v3-turbo-q5_0.bin"), "ggml-large-v3-turbo-q5_0.bin");
  assert.equal(modelFileForId("../ggml-tiny.bin"), null);
  assert.equal(modelFileForId("gemini-3.8-flash"), null);
  assert.equal(modelFileForId(""), null);
  assert.equal(isWhisperModelValue("medium"), true);
  assert.equal(isWhisperModelValue("nova-3"), false);
});

test("cloud -> whisper_local snaps a leftover cloud model to the local default", () => {
  assert.equal(normalizeSttModelForProvider("whisper_local", "gemini-3.8-flash"), "ggml-small.bin");
  assert.equal(normalizeSttModelForProvider("whisper_local", ""), "ggml-small.bin");
  assert.equal(normalizeSttModelForProvider("whisper_local", "ggml-base.bin"), "ggml-base.bin");
  assert.equal(normalizeSttModelForProvider("whisper_local", "tiny"), "ggml-tiny.bin");
});

test("whisper_local -> cloud resets a GGML model so it cannot leak across", () => {
  assert.equal(normalizeSttModelForProvider("gemini", "ggml-small.bin"), "");
  assert.equal(normalizeSttModelForProvider("deepgram", "ggml-tiny.bin"), "");
  assert.equal(normalizeSttModelForProvider("gemini", "gemini-2.5-flash"), "gemini-2.5-flash");
  assert.equal(normalizeSttModelForProvider("speechmatics", ""), "");
});

test("readiness checklist is fully green when runtime, model and ffmpeg exist", () => {
  const items = readinessItems(status(), true);
  assert.deepEqual(items.map((item) => item.key), ["binary", "model", "ffmpeg"]);
  assert.ok(items.every((item) => item.ok && item.reason === ""));
  assert.equal(firstMissingReason(items), null);
});

test("readiness checklist gives a specific reason per missing part", () => {
  const missingAll = readinessItems(null, false);
  assert.equal(missingAll[0].reason, "Install whisper.cpp runtime first");
  assert.equal(missingAll[1].reason, "Download selected model (ggml-small.bin)");
  assert.equal(missingAll[2].reason, "Install FFmpeg sidecar");
  assert.equal(firstMissingReason(missingAll), "Install whisper.cpp runtime first");

  const noModel = readinessItems(status({
    readiness: { ready: false, binary: true, model: false, ffmpeg: true },
    models: status().models.map((model) => ({ ...model, downloaded: false })),
  }), true);
  assert.equal(noModel[0].ok, true);
  assert.equal(noModel[1].ok, false);
  assert.equal(firstMissingReason(noModel), "Download selected model (ggml-small.bin)");
});

test("readiness follows the draft-selected model before Save", () => {
  // Backend active model is small (not downloaded in this fixture the
  // downloaded one is small; flip the fixture: tiny downloaded, small not).
  const payload = status({
    models: status().models.map((model) => ({
      ...model,
      downloaded: model.id === "tiny",
    })),
    readiness: { ready: false, binary: true, model: false, ffmpeg: true },
  });
  // Saved active model (small) is missing -> model not ok.
  const savedItems = readinessItems(payload, true);
  assert.equal(savedItems[1].ok, false);
  assert.equal(savedItems[1].reason, "Download selected model (ggml-small.bin)");
  // Draft picks tiny (downloaded) -> immediately ok, no Save needed.
  const draftItems = readinessItems(payload, true, "ggml-tiny.bin");
  assert.equal(draftItems[1].ok, true);
  assert.equal(draftItems[1].reason, "");
  // Draft picks by id form too.
  assert.equal(readinessItems(payload, true, "tiny")[1].ok, true);
  // Draft picks medium (missing) -> reason names the draft file.
  const draftMissing = readinessItems(payload, true, "ggml-medium.bin");
  assert.equal(draftMissing[1].ok, false);
  assert.equal(draftMissing[1].reason, "Download selected model (ggml-medium.bin)");
  assert.equal(firstMissingReason(draftMissing), "Download selected model (ggml-medium.bin)");
});

test("two-step delete arm toggles, moves between rows, and labels confirm", () => {
  assert.equal(toggleDeleteArm(null, "tiny"), "tiny");
  assert.equal(deleteButtonLabel("tiny", "tiny"), "Confirm delete");
  assert.equal(deleteButtonLabel("tiny", "base"), "Delete");
  assert.equal(toggleDeleteArm("tiny", "tiny"), null);
  assert.equal(toggleDeleteArm("tiny", "base"), "base");
});

test("busy guard blocks a second whisper action while one is running", () => {
  assert.equal(canStartWhisperAction(null), true);
  assert.equal(isWhisperActionBusy(null), false);
  assert.equal(canStartWhisperAction("install-binary"), false);
  assert.equal(isWhisperActionBusy("download:small"), true);
});

test("active model lookup follows the status payload", () => {
  const payload = status();
  assert.equal(activeModelItem(payload)?.id, "small");
  assert.equal(modelItemFor(payload, "ggml-medium.bin")?.id, "medium");
  assert.equal(modelItemFor(payload, "medium")?.downloaded, false);
  assert.equal(modelItemFor(payload, "nope"), null);
  assert.equal(activeModelItem(null), null);
});
