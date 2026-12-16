import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import {
  DESKTOP_WINDOWS_CAPABILITIES,
  MOBILE_STANDALONE_CAPABILITIES,
  normalizeCapabilities,
} from "../src/lib/platformCapabilities.ts";
import {
  canShowAutoTranscribeNoCaption,
  fallbackSettingsSection,
  fallbackView,
  modelDiscoveryNotice,
  visibleNavItems,
  visibleSettingsSections,
} from "../src/lib/capabilities.ts";
import { MockBridge } from "../src/lib/mockBridge.ts";

const DESKTOP_CAPABILITIES = DESKTOP_WINDOWS_CAPABILITIES;
const MOBILE_CAPABILITIES = MOBILE_STANDALONE_CAPABILITIES;

const here = dirname(fileURLToPath(import.meta.url));
const readSrc = (rel: string) =>
  readFileSync(join(here, "..", "src", rel), "utf-8");

test("desktop capabilities: everything on except share intent (zero regression)", () => {
  assert.equal(DESKTOP_CAPABILITIES.platform, "windows");
  assert.equal(DESKTOP_CAPABILITIES.can_download_media, true);
  assert.equal(DESKTOP_CAPABILITIES.can_transcribe_local_whisper, true);
  assert.equal(DESKTOP_CAPABILITIES.can_record_system_audio, true);
  assert.equal(DESKTOP_CAPABILITIES.can_export_pdf, true);
  assert.equal(DESKTOP_CAPABILITIES.can_export_html, true);
  assert.equal(DESKTOP_CAPABILITIES.can_open_output_folder, true);
  assert.equal(DESKTOP_CAPABILITIES.supports_watchlist, true);
  assert.equal(DESKTOP_CAPABILITIES.supports_share_intent, false);
});

test("mobile capabilities: desktop-only surfaces off, share intent on", () => {
  assert.equal(MOBILE_CAPABILITIES.platform, "android");
  assert.equal(MOBILE_CAPABILITIES.can_download_media, false);
  assert.equal(MOBILE_CAPABILITIES.can_transcribe_local_whisper, false);
  assert.equal(MOBILE_CAPABILITIES.can_record_system_audio, false);
  assert.equal(MOBILE_CAPABILITIES.can_export_pdf, false);
  assert.equal(MOBILE_CAPABILITIES.can_export_html, false);
  assert.equal(MOBILE_CAPABILITIES.can_open_output_folder, false);
  assert.equal(MOBILE_CAPABILITIES.supports_watchlist, false);
  assert.equal(MOBILE_CAPABILITIES.supports_share_intent, true);
});

test("normalizeCapabilities fills desktop defaults and validates platform", () => {
  assert.deepEqual(normalizeCapabilities(undefined), DESKTOP_CAPABILITIES);
  assert.deepEqual(normalizeCapabilities(null), DESKTOP_CAPABILITIES);
  const partial = normalizeCapabilities({ platform: "android", supports_share_intent: true });
  assert.equal(partial.platform, "android");
  assert.equal(partial.supports_share_intent, true);
  assert.equal(partial.can_download_media, true); // filled from desktop defaults
  const bogus = normalizeCapabilities({ platform: "toaster" as never });
  assert.equal(bogus.platform, "web");
});

test("MockBridge defaults to desktop capabilities and honors override", async () => {
  const desktop = new MockBridge();
  assert.deepEqual(desktop.capabilities, DESKTOP_CAPABILITIES);
  const mobile = new MockBridge(MOBILE_CAPABILITIES);
  assert.deepEqual(mobile.capabilities, MOBILE_CAPABILITIES);
  const boot = await mobile.get_bootstrap();
  assert.equal(boot.ok, true);
  assert.deepEqual(boot.data?.platform_capabilities, MOBILE_CAPABILITIES);
});

test("MockBridge getPlatformCapabilities resolves caps", async () => {
  const mobile = new MockBridge(MOBILE_STANDALONE_CAPABILITIES);
  assert.deepEqual(await mobile.getPlatformCapabilities(), MOBILE_STANDALONE_CAPABILITIES);
  const desktop = new MockBridge();
  assert.deepEqual(await desktop.getPlatformCapabilities(), DESKTOP_WINDOWS_CAPABILITIES);
});

test("pure gating helpers: desktop all-visible, mobile nav/settings hidden", () => {
  const desktopNav = visibleNavItems(DESKTOP_WINDOWS_CAPABILITIES);
  assert.deepEqual(desktopNav, {
    batch: true, live: true, import: true, manual: true, watchlist: true,
  });
  const mobileNav = visibleNavItems(MOBILE_STANDALONE_CAPABILITIES);
  assert.deepEqual(mobileNav, {
    batch: true, live: false, import: false, manual: true, watchlist: false,
  });
  assert.equal(visibleSettingsSections(DESKTOP_WINDOWS_CAPABILITIES).transcription, true);
  assert.equal(visibleSettingsSections(MOBILE_STANDALONE_CAPABILITIES).transcription, false);
  assert.equal(canShowAutoTranscribeNoCaption(MOBILE_STANDALONE_CAPABILITIES), false);
  assert.equal(canShowAutoTranscribeNoCaption(DESKTOP_WINDOWS_CAPABILITIES), true);
});

test("fallbackView/fallbackSettingsSection: mobile falls back, desktop untouched", () => {
  assert.equal(fallbackView("watchlist", MOBILE_STANDALONE_CAPABILITIES), "batch");
  assert.equal(fallbackView("meetings", MOBILE_STANDALONE_CAPABILITIES), "batch");
  assert.equal(fallbackView("watchlist", DESKTOP_WINDOWS_CAPABILITIES), "watchlist");
  assert.equal(fallbackView("meetings", DESKTOP_WINDOWS_CAPABILITIES), "meetings");
  assert.equal(fallbackView("document", MOBILE_STANDALONE_CAPABILITIES), "document");
  assert.equal(
    fallbackSettingsSection("transcription", MOBILE_STANDALONE_CAPABILITIES),
    "ai",
  );
  assert.equal(
    fallbackSettingsSection("transcription", DESKTOP_WINDOWS_CAPABILITIES),
    "transcription",
  );
});

test("modelDiscoveryNotice: soft vs hard vs ok (M2.2)", () => {
  assert.equal(modelDiscoveryNotice({ ok: true }), null);
  assert.equal(modelDiscoveryNotice({ ok: true, discovery_unsupported: true }), null);
  assert.equal(modelDiscoveryNotice({ ok: false, discovery_unsupported: true }), "soft");
  assert.equal(modelDiscoveryNotice({ ok: false, discovery_unsupported: false }), "error");
  assert.equal(modelDiscoveryNotice({ ok: false }), "error");
});

test("views gate desktop-only surfaces on capabilities (source pins)", () => {
  const helpers = readSrc("lib/capabilities.ts");
  assert.match(helpers, /supports_watchlist/);
  assert.match(helpers, /can_record_system_audio/);
  assert.match(helpers, /can_transcribe_local_whisper/);
  assert.match(helpers, /can_open_output_folder/);
  const rail = readSrc("components/Rail.tsx");
  assert.match(rail, /visibleNavItems/);
  assert.match(rail, /can_export_pdf/);
  const meetings = readSrc("views/MeetingsMedia.tsx");
  assert.match(meetings, /can_record_system_audio/);
  const transcription = readSrc("views/settings/TranscriptionSection.tsx");
  assert.match(transcription, /can_transcribe_local_whisper/);
  assert.match(transcription, /canShowAutoTranscribeNoCaption/);
  const settings = readSrc("views/SettingsModal.tsx");
  assert.match(settings, /visibleSettingsSections/);
});
