import test from "node:test";
import assert from "node:assert/strict";

import { mergeBootstrapStatus } from "../src/lib/bootstrapStatus.ts";
import type { Bootstrap, Config } from "../src/lib/types.ts";

function makeConfig(activeModel: string): Config {
  return {
    ai_profiles: [],
    ai_active_profile_id: "profile-3",
    ai_active_model: activeModel,
  } as unknown as Config;
}

function makeBootstrap(config: Config, readiness: boolean): Bootstrap {
  return {
    version: "1.9.0",
    ytdlp_version: "2026.01.01",
    config,
    presets: [],
    archive_count: 0,
    active_job: null,
    output_dir: "Output",
    stt_readiness: {
      gemini: { ready: readiness, configured: readiness, reused_from_ai: false, locked: false },
    },
  };
}

test("a status refresh keeps the live config object identity", () => {
  // App.onSaved sets bootstrap.config from the save response, then polls
  // get_bootstrap(). Replacing config again resets the modal draft.
  const liveConfig = makeConfig("model-1");
  const live = makeBootstrap(liveConfig, false);
  const fresh = makeBootstrap(makeConfig("model-1"), true);

  const merged = mergeBootstrapStatus(live, fresh);

  assert.equal(merged.config, liveConfig);
  assert.equal(merged.stt_readiness?.gemini.ready, true);
});

test("a status refresh merges the whisper status when present", () => {
  const live = makeBootstrap(makeConfig("model-1"), true);
  const fresh = makeBootstrap(makeConfig("model-1"), false);
  const whisperStatus = {
    binary: { available: true, variant: "blas", path: "bin/whisper/whisper-cli.exe", version: "b5907", manifest: {} },
    models: [],
    readiness: { ready: true, binary: true, model: true, ffmpeg: true },
    active_model: "ggml-tiny.bin",
    active_variant: "blas",
  } as Bootstrap["whisper_status"];
  fresh.whisper_status = whisperStatus;

  const merged = mergeBootstrapStatus(live, fresh);

  assert.equal(merged.whisper_status, whisperStatus);
  // Absent in a later poll -> the live value is preserved.
  const fresh2 = makeBootstrap(makeConfig("model-1"), false);
  assert.equal(mergeBootstrapStatus(merged, fresh2).whisper_status, whisperStatus);
});

test("a status refresh preserves fields absent from the poll", () => {
  const live = makeBootstrap(makeConfig("model-1"), true);
  const fresh = makeBootstrap(makeConfig("model-1"), true);
  delete (fresh as Partial<Bootstrap>).stt_readiness;

  const merged = mergeBootstrapStatus(live, fresh);

  assert.deepEqual(merged.stt_readiness, live.stt_readiness);
  assert.equal(merged.version, live.version);
});
