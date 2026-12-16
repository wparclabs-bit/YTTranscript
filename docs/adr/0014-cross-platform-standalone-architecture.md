# Cross-platform standalone architecture (Windows desktop → Android → Apple)

Status: Accepted — planning record authored 2026-12-16 on
`docs/v1.15-cross-platform-foundation` (Milestone 1, M1.1). This change is
documentation-only: no application code, tests, packaging, or tags are
modified by it. Implementation proceeds milestone by milestone (see §6);
the Capacitor version gate in §5 must be re-verified at Milestone 3 kickoff.

## Context

YTTranscript v1.14.0 (merge `3e26336`, tag `v1.14.0`) is a portable Windows
11 desktop app: PyWebView 6.2.1 (`edgechromium`) serving the offline React
Studio from `frontend/dist`, with a pure-Python backend in `src/` behind
`UiBridge` (`src/ui_bridge.py`, 3,446 lines) and credentials in the Windows
DPAPI vault (`src/secret_vault.py`, ADR 0009). The forward plan now expands
the product beyond Windows:

- **Android (standalone first)** — the first mobile target.
- **Apple ecosystem** — iPhone (iOS) and macOS afterwards.

Three facts from the current codebase shape every decision below:

1. **One UI already exists.** The React 18 + TypeScript + Tailwind frontend
   talks to the backend through one typed seam: the `Bridge` type
   (`frontend/src/lib/types.ts`), implemented by `RealBridge`
   (`frontend/src/lib/bridge.ts`, over `window.pywebview.api`) and
   `MockBridge` (`frontend/src/lib/mockBridge.ts`), selected by
   `getBridge()`. Every view already renders against that seam, never
   against Python directly.
2. **Provider knowledge is duplicated in prose and tuples.** Quick-add
   templates live as `PROVIDER_TEMPLATES` in `src/config_manager.py`;
   protocol defaults live in `src/ai_providers.py`. ADR 0009 (§Protocols)
   records an Anthropic `max_tokens` default of 4096, but the shipped code
   uses `ANTHROPIC_DEFAULT_MAX_TOKENS = 8192` (`src/ai_providers.py:33`).
   ADR 0009 is an accepted historical record and is deliberately left
   untouched by this change; the code value is the source of truth, and
   §4 moves this class of metadata into shared data files so the drift
   cannot silently recur.
3. **The vault is Windows-only and silently forgiving.** `_load_vault()`
   (`src/secret_vault.py`) returns an empty vault on corrupt JSON, so a
   damaged `data/secrets.dat` is indistinguishable from “no keys saved”,
   and `list_active_secrets()` decrypts every entry for log scrubbing.
   Both are acceptable at Windows-only scale and neither survives four
   platforms unchanged (§4, Milestone 1 M1.2).

## Decision

### 1. Product goal and platform order

- Expand YTTranscript from Windows-only portable desktop to **Android
  (standalone first)**, then the **Apple ecosystem (iPhone iOS + macOS)**.
- Mobile apps run **100% standalone on-device**: no companion PC, no
  self-hosted server, no required account. A phone with only a BYOK
  (bring-your-own-key) AI provider key must be able to fetch a transcript
  and produce a summary by itself.
- Desktop (Windows, then macOS) keeps its current portable,
  offline-first posture. Mobile is an additional runtime for the same
  product, not a replacement shell.

### 2. UI and bridge architecture: one codebase, one strict boundary

- The existing React 18 + TypeScript + Tailwind frontend (`frontend/`)
  remains the **single UI codebase** for Windows, macOS, Android, and iOS.
  No per-platform React forks; platform differences are expressed through
  the bridge and responsive layout, never through copied views.
- `frontend/src/lib/bridge.ts` (with the `Bridge` type in
  `frontend/src/lib/types.ts`) is formalized as the **strict
  cross-platform boundary**. Views depend only on `Bridge`; platform
  runtimes supply an implementation (`RealBridge` for PyWebView today,
  `CapacitorBridge` for mobile in Milestone 3, `MockBridge` for offline
  demos/tests).
- A **`PlatformCapabilities`** contract is added to `Bridge` (Milestone 1,
  M1.4) so desktop-only capabilities are feature-gated cleanly:
  local Whisper (`whisper_local`), the `yt-dlp` download fallback,
  WASAPI loopback live recording, and native PDF/HTML export are
  available on desktop runtimes and absent — hidden or explained, never
  dead buttons — on mobile runtimes.

### 3. Platform runtime and storage matrix

| Platform | When | Shell | Backend bridge | Secret store |
|---|---|---|---|---|
| Windows (current) | shipped (v1.14.0) | PyWebView + Python 3.12 | `UiBridge` (Python) | Windows DPAPI (`SecretStore`) |
| Android | Milestone 3 (`v2.0.0-android`) | Capacitor wrapping `frontend/dist` | TypeScript `CapacitorBridge` + native `CapacitorHttp` | Android Keystore (AES-GCM) |
| iOS / iPhone | Milestone 4 (`v2.1.0-apple`) | Capacitor via Swift Package Manager (no CocoaPods) | shared TypeScript `CapacitorBridge` + native `CapacitorHttp` | iOS Keychain |
| macOS | Milestone 4 (`v2.1.0-apple`) | PyWebView (Cocoa/WebKit) + Python 3.12 | `UiBridge` (Python) | macOS Keychain (`SecretStore`) |

- Desktop storage stays portable under `app_root()` (ADR 0001) on both
  Windows and macOS; only the credential backend changes.
- Mobile storage uses each platform's app sandbox. `CapacitorHttp`
  (native HTTP) is used instead of browser `fetch` so CORS does not apply
  to AI-provider calls and caption-track fetches.
- Android ships before iOS/macOS: it validates the standalone mobile
  product (share intent, caption fetching, BYOK summarization, Keystore
  secrets) without Apple signing/review lead times.

### 4. Store policy, engines, shared data, and secrets

- **No Python, no `yt-dlp`, no video-stream downloads on mobile.**
  Mobile builds must not bundle Python or `yt-dlp` binaries and must not
  download video streams. Instead they fetch text caption tracks
  directly over native HTTP and summarize with BYOK AI providers. This
  keeps Google Play and Apple App Store review clean (no downloadable
  media-extraction engine, no third-party code execution beyond the
  published app).
- **Single source of truth for provider metadata.** Provider templates
  and model capability metadata move into shared JSON files —
  `shared/providers.json` and `shared/models.json` — consumed by both
  Python (desktop) and TypeScript (mobile) (Milestone 1, M1.3). The
  Anthropic default-token drift noted in Context is the motivating
  example: capability data in versioned JSON, loaded by both runtimes
  with tests pinning the shipped defaults.
- **`SecretStore` abstraction.** A platform-agnostic interface
  (`get`, `set`, `delete`, `status`) fronts every credential backend —
  Windows DPAPI today, Android Keystore, iOS/macOS Keychain later
  (Milestone 1, M1.2; adapters in Milestones 3–4). Statuses keep today's
  vocabulary (`configured` / `missing` / `locked_other_pc` equivalents)
  and hints stay last-4 + `••••`, outside ciphertext.
- **Harden the DPAPI vault first** (Milestone 1, M1.2), before any new
  adapter is written against it:
  - last-4 key hints on every write-only payload;
  - `.bak` backup of the previous vault file on save, with corruption
    surfaced to the user instead of silently loading as an empty vault
    (today `_load_vault()` swallows corrupt JSON — see Context);
  - atomic profile+key writes (config and vault never disagree about a
    half-saved profile);
  - scrubbing limited to the **active** key(s) instead of decrypting
    every vault entry (`list_active_secrets()` today);
  - removal of legacy plaintext fallbacks;
  - **explicitly preserve Gemini STT profile-key reuse**
    (`stt_reuse_gemini_ai_key`, ADR 0011): when Gemini STT has no
    dedicated key, the configured Gemini AI profile key is reused —
    hardening must not break this path.

### 5. Capacitor version and plugin compatibility gate

- **Target Capacitor 9** (Swift Package Manager-native, Node 24) by
  default for both Android (Milestone 3) and iOS (Milestone 4).
- **Documented fallback: Capacitor 8** (Node 22), used only if the chosen
  open-source secure-storage plugin (e.g.
  `@aparajita/capacitor-secure-storage`) lacks a stable Capacitor 9
  release at Milestone 3 kickoff.
- Milestone 3.2 is an explicit compatibility spike: verify the plugin's
  stable release line against aliased Capacitor majors, record the pinned
  versions here by addendum, and only then build `CapacitorBridge`
  (M3.3) on top. No plugin is adopted on a pre-release line silently.

### 6. Phased delivery (Milestones 1–4)

| Milestone | Version | Scope (tracked on GitHub Project #3) |
|---|---|---|
| 1 — Repo hygiene, vault hardening & cross-platform contracts | `v1.15.0` | M1.1 this ADR + v1.14.0 doc sync; M1.2 `SecretStore` + DPAPI hardening (§4); M1.3 `shared/providers.json` + `shared/models.json`; M1.4 `PlatformCapabilities` on `Bridge`/`MockBridge` |
| 2 — Smart multi-model & modular bridge | `v1.16.0` | M2.1 split `src/ui_bridge.py` (3,446 lines) into domain sub-bridges with zero JS API regressions; M2.2 `ai_providers.py` protocol adapter registry + POST retry/idempotency guardrails + soft `/models` discovery fallback; M2.3 model-aware chunking, pre-flight context warnings, rich `ai_saved_models` presets |
| 3 — Android standalone app | `v2.0.0-android` | M3.1 responsive mobile UI (bottom navigation, slide-over sheets, `safe-area-inset`, touch targets, zero desktop regression); M3.2 Capacitor + Keystore spike (§5); M3.3 TypeScript `CapacitorBridge` (native `CapacitorHttp` AI adapters, store-safe caption fetcher, shared chunker/summarizer, local document store); M3.4 Share Intent + signed APK/AAB pipeline |
| 4 — Apple ecosystem | `v2.1.0-apple` | M4.1 Capacitor iOS (SPM), iOS Keychain `SecretStore` adapter, iOS Share Extension; M4.2 macOS Keychain backend, PyWebView WebKit verification, signed `.app`/`.dmg` packaging |

## Consequences

- One React codebase serves four platforms; a view feature exists once
  and is gated by `PlatformCapabilities`, not forked.
- Mobile correctness depends on a TypeScript twin of the summarization
  core (chunker, caption parsing, provider adapters). The shared JSON
  catalogs (§4) and the `Bridge` seam are what keep the twin from
  drifting away from the Python original; M2.1/M2.2 modularization is
  sequenced before M3.3 for exactly this reason.
- Store policy is satisfied by construction: no bundled interpreters or
  download engines on mobile, caption text + BYOK AI only.
- Credential handling becomes portable across DPAPI/Keystore/Keychain
  behind one interface — at the cost of hardening the vault now (M1.2)
  instead of discovering its gaps on a second platform.
- Desktop invariants from ADR 0001/0009/0011/0013 (portable storage,
  write-only keys, single-job lock, anti-429 queue) are unchanged on
  desktop runtimes; mobile runtimes get their own store-safe equivalents
  rather than weakening desktop rules.

**Explicit non-goals**

- No cross-device cloud sync server in v2.0 (documents stay on-device;
  export/share moves them deliberately).
- No system-audio (loopback) recording on mobile.
- No Python/`yt-dlp` bundling or stream downloading on mobile (§4).
- No second, native UI codebase per platform.

## Alternatives considered

- **Android/iOS as thin companions to a desktop PC:** smaller first
  step, but violates the standalone on-device requirement and makes the
  product useless without a Windows machine — rejected.
- **One native app per platform (Kotlin/SwiftUI):** best platform feel,
  worst economics — it forks the Studio, duplicates every future feature,
  and discards the working React investment — rejected.
- **Bundle Python (e.g. embedded CPython) into mobile builds:** would
  reuse `UiBridge` verbatim, but bloats the app, complicates store
  review, and still cannot ship `yt-dlp` acceptably — rejected by §4
  store policy.
- **Browser/PWA-only mobile:** zero packaging, but no reliable Keystore/
  Keychain-backed secret store, no Share Intent integration, and
  browser-CORS limits on provider calls — rejected in favor of Capacitor
  wrapping the same `frontend/dist`.

## References

- ADR 0001 — portable storage and root resolution (`app_root()`).
- ADR 0009 — multi-provider profiles and DPAPI vault (accepted; left
  untouched — the `ANTHROPIC_DEFAULT_MAX_TOKENS = 8192` vs documented
  4096 drift is recorded in Context above, with code as source of truth).
- ADR 0011 — v1.8 Audio & Meeting Engine (cloud STT keys `stt:<provider>`,
  Gemini AI-key reuse preserved by §4).
- ADR 0013 — v1.9.0 live WASAPI recorder (desktop-only capability gated
  by `PlatformCapabilities`, §2).
- [`../ARCHITECTURE.md`](../ARCHITECTURE.md) §6 (bridge surface),
  [`../../ROADMAP.md`](../../ROADMAP.md) (Milestones 1–4),
  [`../PROGRESS.md`](../PROGRESS.md) (current stage).
- Code seams: `frontend/src/lib/types.ts` (`Bridge`),
  `frontend/src/lib/bridge.ts` (`RealBridge`, `getBridge()`),
  `frontend/src/lib/mockBridge.ts`, `src/ui_bridge.py`,
  `src/secret_vault.py`, `src/config_manager.py`
  (`PROVIDER_TEMPLATES`), `src/ai_providers.py`
  (`ANTHROPIC_DEFAULT_MAX_TOKENS`).
- GitHub Project #3 *YTTranscript Super App Roadmap* (`wparclabs-bit`):
  Milestones M1.1–M4.2 tracked as issues in `Ready`/`Backlog` (M1.1
  under review).
