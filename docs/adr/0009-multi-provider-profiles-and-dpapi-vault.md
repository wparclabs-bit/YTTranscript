# Multi-provider profiles and DPAPI vault

Status: accepted — implemented on `feat/multi-provider-secure-vault` (no version bump, no tag yet).

## Context

YTTranscript v1.5.1 supported exactly one AI endpoint: a flat `ai_api_base_url` /
`ai_api_key` / `ai_model` triple stored in plaintext JSON in `data/config.json` and
returned in full to the frontend by `UiBridge.get_bootstrap` / `save_settings`.
The feature request adds:

1. multiple AI providers/models (OpenAI-compatible, Anthropic, Gemini),
2. saved and recent provider+model combinations for one-click reuse,
3. strict secret security: keys are write-only from the UI's perspective and are
   never stored, returned, logged or committed in plaintext.

## Decision

Separate three concepts that the flat v1 config conflated:

| Concept | Stored in | Secret? | Contents |
|---|---|---|---|
| **Provider Profiles** | `data/config.json` (`ai_profiles`) | No | `id`, `label`, `kind` (`openai_compatible` \| `anthropic` \| `gemini`), `base_url`, `default_model`, `requires_key` |
| **Saved / Recent Models** | `data/config.json` (`ai_saved_models`, `ai_recent_models`) | No | pinned `(profile_id, model)` favorites and a deduplicated, newest-first history (max 20) |
| **Credentials** | `data/secrets.dat` | **Yes** | DPAPI-encrypted API keys keyed by profile id, plus a non-secret 4-character `hint` outside the ciphertext |

### Credential storage: Windows DPAPI

Keys are encrypted with Windows DPAPI (`crypt32.CryptProtectData` /
`CryptUnprotectData` via stdlib `ctypes`, `CRYPTPROTECT_UI_FORBIDDEN = 0x1`) —
zero new Python dependencies. The vault file is a JSON wrapper
(`version`, `entries{profile_id: {ciphertext_b64, hint, updated_at}}`) written
atomically. The `hint` (first 4 key characters + `••••`, e.g. `sk-p••••`) lives
**outside** the ciphertext so the app can distinguish `missing` from
`locked_other_pc` on bootstrap without decrypting.

### Trade-off vs. ADR 0001 portability

ADR 0001 deliberately makes the folder copyable to any USB drive. DPAPI binds
ciphertext to the current Windows user/machine, so moving the portable folder to
another PC preserves all profiles, saved/recent models and settings gracefully,
but keys decrypt as `locked_other_pc`: the UI prompts for re-entry, nothing
crashes and no setting is lost. Portability of *configuration* is kept;
portability of *secrets* is intentionally sacrificed for at-rest encryption.
This is the explicit trade-off of this ADR.

### Protocols (native HTTP, `requests`, no SDKs)

- `openai_compatible`: `POST <base>/chat/completions` + `GET <base>/models`,
  `Authorization: Bearer` (omitted for keyless local servers such as Ollama).
  Quick-add templates include OpenAI, NVIDIA NIM
  (`https://integrate.api.nvidia.com/v1`), OpenRouter, Ollama (Local) and a
  Custom endpoint; all templates ship with a blank `default_model` — Fetch
  Models populates the choice, and chat calls fail fast with an actionable
  message while the model is blank (model discovery works with `""`).
- `anthropic`: `POST <base>/messages` with `x-api-key` + `anthropic-version:
  2023-06-01`, top-level `system`, `max_tokens` default 4096; `GET <base>/models`.
- `gemini`: `POST <base>/models/{model}:generateContent` with the
  `x-goog-api-key` **header** (never a `?key=` query parameter — keys in URLs
  leak into logs/proxies); `GET <base>/models` filtered to `generateContent`.

All three honor the existing timeouts, retryable `{429,500,502,503,504}` /
fatal `{400,401,403,404}` status policy, cancellation and secret scrubbing.

### Write-only bridge contract

`get_bootstrap` / `save_settings` / events / logs never contain a raw key. The
frontend only receives `api_key_status` (`configured` | `missing` |
`locked_other_pc`) and `api_key_hint`. Keys can be set/replaced/cleared via
dedicated bridge methods but never read back; there is no Show/Hide affordance
for a saved key. `test_ai_connection` / `fetch_ai_models` resolve the saved key
in Python by `profile_id` and only accept an explicitly typed transient key for
an unsaved profile.

## Consequences

- `data/config.json` never contains a raw key after the v1 → v2 auto-migration
  (legacy key moved into the vault and stripped on first load).
- `data/secrets.dat` is gitignored and excluded from the portable ZIP
  (`scripts/package_portable.py`).
- Moving PCs requires re-entering keys once per profile (by design).
- Prompt Presets (`data/prompts.json`, `AI_PRESET_IDS`) are untouched; the new
  concepts are named *Provider Profile* and *Saved / Recent Models* everywhere.
