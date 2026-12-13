import type {
  AudioDevicesResponse,
  Config,
  FfmpegStatus,
  LibraryItem,
  MediaFileInfo,
  Preset,
  RecorderStatus,
  RecordingSessionSummary,
  SttKeyStatuses,
  SttReadinessMap,
  TranscriptItem,
  WatchItem,
  WatchVideo,
  WhisperStatusPayload,
} from "./types";

/** Demo-mode audio engine: installed so the Settings card renders its happy path. */
export const MOCK_FFMPEG_STATUS: FfmpegStatus = {
  available: true,
  source: "bundled_sidecar",
  path: "bin/ffmpeg.exe",
  version: "7.1-full_build",
  can_install: true,
};

/** Demo-mode STT keys: Gemini reuses the configured AI profile key. */
export const MOCK_STT_KEY_STATUSES: SttKeyStatuses = {
  gemini: { status: "reusing_ai_profile", hint: "AIza••••", reused_from_ai: true },
  speechmatics: { status: "missing", hint: "", reused_from_ai: false },
  deepgram: { status: "missing", hint: "", reused_from_ai: false },
  assemblyai: { status: "missing", hint: "", reused_from_ai: false },
  // Phase B: keyless local provider — synthetic entry, never a vault read.
  whisper_local: { status: "configured", hint: "local", reused_from_ai: false },
};

/** Demo-mode boolean readiness: same resolver result, no key metadata at all. */
export const MOCK_STT_READINESS: SttReadinessMap = {
  gemini: { ready: true, configured: false, reused_from_ai: true, locked: false },
  speechmatics: { ready: false, configured: false, reused_from_ai: false, locked: false },
  deepgram: { ready: false, configured: false, reused_from_ai: false, locked: false },
  assemblyai: { ready: false, configured: false, reused_from_ai: false, locked: false },
  // Demo: runtime installed but the active model (small) is not downloaded yet.
  whisper_local: { ready: false, configured: true, reused_from_ai: false, locked: false },
};

/** Demo-mode local whisper status (ADR 0012): blas runtime in, tiny model in. */
export const MOCK_WHISPER_STATUS: WhisperStatusPayload = {
  hardware: {
    cpu_threads: 8,
    gpu_name: null,
    driver_version: null,
    cuda_version: null,
    nvidia_smi: false,
    recommended_variant: "blas",
  },
  binary: {
    available: true,
    variant: "blas",
    path: "bin/whisper/whisper-cli.exe",
    version: "b5907",
    manifest: {
      tag: "b5907",
      variant: "blas",
      asset: "whisper-blas-bin-x64.zip",
      sha256: "98a4691eb23a3a2afe91b0773bea5b2b4bcd5e7432a49e588724e84268711f11",
      bytes: 21955392,
      installed_at: "2026-12-12T00:00:00Z",
    },
  },
  models: [
    {
      id: "tiny", file: "ggml-tiny.bin", size: 77691713,
      sha256: "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21",
      url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.bin",
      downloaded: true, path: "data/models/whisper/ggml-tiny.bin", size_bytes: 77691713,
    },
    {
      id: "base", file: "ggml-base.bin", size: 147951465,
      sha256: "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe",
      url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin",
      downloaded: false, path: "data/models/whisper/ggml-base.bin", size_bytes: 0,
    },
    {
      id: "small", file: "ggml-small.bin", size: 487601967,
      sha256: "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b",
      url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin",
      downloaded: false, path: "data/models/whisper/ggml-small.bin", size_bytes: 0,
    },
    {
      id: "large-v3-turbo-q5_0", file: "ggml-large-v3-turbo-q5_0.bin", size: 574041195,
      sha256: "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
      url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
      downloaded: false, path: "data/models/whisper/ggml-large-v3-turbo-q5_0.bin", size_bytes: 0,
    },
    {
      id: "medium", file: "ggml-medium.bin", size: 1533763059,
      sha256: "6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208",
      url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-medium.bin",
      downloaded: false, path: "data/models/whisper/ggml-medium.bin", size_bytes: 0,
    },
  ],
  readiness: { ready: false, binary: true, model: false, ffmpeg: true },
  active_model: "ggml-small.bin",
  active_variant: "blas",
};

/** Demo-mode media picker result (real mode uses the native OPEN_DIALOG). */
export const MOCK_MEDIA_FILE: MediaFileInfo = {
  path: "D:\\Meetings\\2026-12-12 Weekly Sync.mp4",
  name: "2026-12-12 Weekly Sync.mp4",
  ext: ".mp4",
  size_bytes: 184_320_000,
  title: "2026 12 12 Weekly Sync",
};

/** Phase C demo devices: a WASAPI mic and the default output's loopback twin. */
export const MOCK_AUDIO_DEVICES: AudioDevicesResponse = {
  available: true,
  error: null,
  mics: [
    {
      index: 20,
      name: "Microphone (Anker PowerConf C200)",
      host_api: "Windows WASAPI",
      sample_rate: 48000,
      channels: 2,
      max_output_channels: 0,
      is_loopback: false,
      is_default: true,
    },
    {
      index: 21,
      name: "Headset Microphone (Jabra Evolve2 65)",
      host_api: "Windows WASAPI",
      sample_rate: 16000,
      channels: 1,
      max_output_channels: 0,
      is_loopback: false,
      is_default: false,
    },
  ],
  loopbacks: [
    {
      index: 25,
      name: "FxSound Speakers (FxSound Audio Enhancer) [Loopback]",
      host_api: "Windows WASAPI",
      sample_rate: 48000,
      channels: 2,
      max_output_channels: 0,
      is_loopback: true,
      is_default: true,
    },
    {
      index: 22,
      name: "Headphone (Realtek(R) Audio) [Loopback]",
      host_api: "Windows WASAPI",
      sample_rate: 48000,
      channels: 6,
      max_output_channels: 0,
      is_loopback: true,
      is_default: false,
    },
  ],
  default_mic_index: 20,
  default_loopback_index: 25,
};

/** Phase C demo sessions: one crashed recording + one transcribed meeting. */
export const MOCK_RECORDING_SESSIONS: RecordingSessionSummary[] = [
  {
    session_id: "rec_20261212_090000_weekly",
    status: "completed",
    mode: "dual",
    started_at: "2026-12-12T09:00:00+00:00",
    ended_at: "2026-12-12T09:38:00+00:00",
    active_duration_sec: 2280,
    segments: 38,
    size_bytes: 218_400_000,
    has_mic_signal: true,
    has_system_signal: true,
    transcribed_at: "2026-12-12T09:42:00+00:00",
    output_dir: "D:\\WingAI\\Projects\\YT-Transcript\\Output\\_Meetings\\2026-12-12_Weekly Sync",
    devices: {
      mic: { index: 20, name: "Microphone (Anker PowerConf C200)", sample_rate: 48000, channels: 2 },
      system: { index: 25, name: "FxSound Speakers [Loopback]", sample_rate: 48000, channels: 2 },
    },
  },
  {
    session_id: "rec_20261211_140000_crashed",
    status: "recording",
    mode: "dual",
    started_at: "2026-12-11T14:00:00+00:00",
    ended_at: null,
    active_duration_sec: 128.4,
    segments: 2,
    size_bytes: 12_300_000,
    has_mic_signal: true,
    has_system_signal: true,
    transcribed_at: null,
    output_dir: null,
    devices: {
      mic: { index: 20, name: "Microphone (Anker PowerConf C200)", sample_rate: 48000, channels: 2 },
      system: { index: 25, name: "FxSound Speakers [Loopback]", sample_rate: 48000, channels: 2 },
    },
  },
  {
    session_id: "rec_20261210_160000_standup",
    status: "completed",
    mode: "mic_only",
    started_at: "2026-12-10T16:00:00+00:00",
    ended_at: "2026-12-10T16:12:00+00:00",
    active_duration_sec: 720,
    segments: 12,
    size_bytes: 34_560_000,
    has_mic_signal: true,
    has_system_signal: false,
    transcribed_at: null,
    output_dir: null,
    devices: {
      mic: { index: 21, name: "Headset Microphone (Jabra Evolve2 65)", sample_rate: 16000, channels: 1 },
      system: null,
    },
  },
];

export const MOCK_RECORDER_STATUS: RecorderStatus = {
  state: "idle",
  session_id: null,
  mode: null,
  active_duration_sec: 0,
  levels: { mic: null, system: null },
  devices: { mic: null, system: null },
  tracks: {},
  mic_silent_warning: false,
  disk_warning: false,
  disk_free_bytes: 42 * 1024 ** 3,
  error: null,
  backend_available: true,
  worker_alive: false,
  manifest_status: null,
  segments: 0,
  warnings: [],
  recoverable_sessions: [MOCK_RECORDING_SESSIONS[1]],
};

export const DEFAULT_CONFIG: Config = {
  cooldown_min_sec: 45,
  cooldown_max_sec: 75,
  max_batch_size: 10,
  use_archive: true,
  cookies_path: "",
  output_dir: "Output",
  strip_non_speech: true,
  paragraph_pause_sec: 1.5,
  ai_auto_summarize: false,
  config_schema_version: 2,
  ai_profiles: [
    {
      id: "openai-default",
      label: "OpenAI",
      kind: "openai_compatible",
      base_url: "https://api.openai.com/v1",
      default_model: "gpt-4o-mini",
      requires_key: true,
      api_key_status: "configured",
      api_key_hint: "sk-d••••",
    },
    {
      id: "nvidia-default",
      label: "NVIDIA NIM",
      kind: "openai_compatible",
      base_url: "https://integrate.api.nvidia.com/v1",
      default_model: "",
      requires_key: true,
      api_key_status: "missing",
      api_key_hint: "",
    },
    {
      id: "anthropic-default",
      label: "Anthropic Claude",
      kind: "anthropic",
      base_url: "https://api.anthropic.com/v1",
      default_model: "claude-sonnet-4-20250514",
      requires_key: true,
      api_key_status: "missing",
      api_key_hint: "",
    },
    {
      id: "ollama-local",
      label: "Ollama (Local)",
      kind: "openai_compatible",
      base_url: "http://localhost:11434/v1",
      default_model: "llama3.1",
      requires_key: false,
      api_key_status: "missing",
      api_key_hint: "",
    },
  ],
  ai_active_profile_id: "openai-default",
  ai_active_model: "gpt-4o-mini",
  ai_saved_models: [
    {
      id: "openai-default::gpt-4o",
      profile_id: "openai-default",
      model: "gpt-4o",
      label: "OpenAI · gpt-4o",
      pinned_at: "2026-12-01T09:00:00+00:00",
    },
  ],
  ai_recent_models: [
    { profile_id: "openai-default", model: "gpt-4o-mini", last_used_at: "2026-12-05T10:00:00+00:00" },
    { profile_id: "ollama-local", model: "llama3.1", last_used_at: "2026-12-03T10:00:00+00:00" },
  ],
  ai_api_base_url: "https://api.openai.com/v1",
  ai_model: "gpt-4o-mini",
  ai_selected_preset: "exhaustive",
  ai_chunk_char_limit: 30000,
  ai_export_pdf: true,
  ai_export_html: false,
  ai_overwrite_existing: false,
  app_update_check_on_startup: true,
  app_update_dismissed_version: "",
  obsidian_vault_dir: "",
  obsidian_subfolder: "YTTranscript",
  obsidian_auto_export: false,
  notion_parent_id: "",
  notion_parent_type: "page",
  notion_auto_export: false,
  notion_token_status: "missing",
  notion_token_hint: "",
  stt_provider: "gemini",
  stt_model: "",
  stt_language: "id_en",
  stt_diarize: true,
  stt_speechmatics_region: "eu1",
  stt_chunk_minutes: 25,
  stt_reuse_gemini_ai_key: true,
  stt_delete_temp_audio: true,
  stt_whisper_variant: "cpu",
  auto_transcribe_no_caption: true,
};

export const PRESETS: Preset[] = [
  {
    id: "exhaustive",
    name: "Exhaustive Analyst",
    file_tag: "Exhaustive",
    customized: false,
    system_prompt:
      "You are an Exhaustive Analyst summarizing a video transcript. Classify the video, write an executive summary, an in-depth breakdown with [MM:SS] citations, 5–10 critical data points, an actionable checklist, and 1–3 focused Mermaid diagrams. Use only information present in the transcript and write in the transcript's language. Return only the finished summary.",
  },
  {
    id: "brief",
    name: "Executive Brief",
    file_tag: "Brief",
    customized: false,
    system_prompt:
      "You are an Executive Brief analyst. Produce a core thesis, 3–5 key pillars with metrics and [MM:SS] citations, strategic implications, and the top 3 action items. Be concise, use only transcript facts, and write in the transcript's language.",
  },
  {
    id: "study",
    name: "Deep Study Notes",
    file_tag: "Study Notes",
    customized: false,
    system_prompt:
      "You are a Deep Study Notes tutor. Produce core concepts, mental models and frameworks, real-world examples with [MM:SS] citations, a key glossary, and an optional Mermaid concept map. Use only transcript facts and the transcript's language.",
  },
  {
    id: "sop",
    name: "Actionable SOP / Playbook",
    file_tag: "SOP",
    customized: false,
    system_prompt:
      "You are an SOP / Playbook writer. Produce prerequisites, exact tools/settings/commands, a numbered step-by-step procedure with [MM:SS] citations and expected outcomes, and a verification checklist. Never invent values; write in the transcript's language.",
  },
  {
    id: "meeting_mom",
    name: "Minutes of Meeting (MoM)",
    file_tag: "MoM",
    customized: false,
    system_prompt:
      "You are a Minutes of Meeting (MoM) writer. Produce an executive summary, key takeaways, key decisions, a strict action-items table (Task | PIC / Owner | Deadline | Status/Notes), and open questions & risks. Map [Speaker N] labels to the provided participant list only when the dialogue supports it, never invent names, and write in the transcript's language.",
  },
  {
    id: "flowchart",
    name: "Editorial Flowchart",
    file_tag: "Flowchart",
    customized: false,
    system_prompt:
      "You are an editorial diagram designer. Return one raw Flowchart JSON v1 value with 1–2 diagrams, 4–9 nodes each, real decisions and branches, 2–6-word labels, and no commentary or Mermaid. Use only transcript facts and the transcript's language.",
  },
  {
    id: "custom",
    name: "Custom Prompt",
    file_tag: "Custom",
    customized: false,
    system_prompt:
      "You are a helpful video transcript analyst. Replace this instruction with your own custom instructions. Cite [MM:SS] timestamps where useful, use only information present in the transcript, and return only the finished summary.",
  },
];

const THUMB_COLORS: Record<string, [string, string]> = {
  "Ekspor Indonesia": ["#d97757", "#8a4b33"],
  "Tech Talks": ["#6f8f7a", "#2f4a3c"],
  "Archive Channel": ["#8a8177", "#4a453f"],
};

export function thumbnailDataUrl(channel: string): string {
  const [from, to] = THUMB_COLORS[channel] ?? ["#d97757", "#6b422f"];
  const initials = channel
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word[0] ?? "")
    .join("")
    .toUpperCase();
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient></defs><rect width="320" height="180" fill="url(#g)"/><circle cx="264" cy="36" r="52" fill="rgba(255,255,255,0.12)"/><text x="26" y="120" font-family="Segoe UI, sans-serif" font-size="52" font-weight="700" fill="rgba(255,255,255,0.9)">${initials}</text><rect x="26" y="138" width="120" height="4" rx="2" fill="rgba(255,255,255,0.35)"/></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

const INCOTERMS_SUMMARY = [
  "# Panduan Ekspor: Incoterms & Dokumen",
  "",
  "> **Rangkuman eksekutif** — Negosiasi ekspor yang aman bertumpu pada tiga hal: pemilihan Incoterm yang tepat, dokumen pembayaran yang lengkap, dan perhitungan biaya yang transparan.",
  "",
  "## 1. Rangkuman Eksekutif",
  "",
  "Video ini menjelaskan alur praktis ekspor dari penerimaan PO hingga barang keluar dari pelabuhan. Fokus utamanya adalah **pembagian risiko** antara penjual dan pembeli serta dokumen yang harus siap sebelum pengapalan.",
  "",
  "## 2. Matriks Incoterm",
  "",
  "| Incoterm | Risiko berpindah | Biaya utama | Cocok untuk |",
  "|---|---|---|---|",
  "| EXW | Di gudang penjual | Pembeli menanggung semua | Pembeli dengan forwarder sendiri |",
  "| FOB | Di atas kapal | Penjual sampai pelabuhan | Ekspor laut standar |",
  "| CIF | Di pelabuhan tujuan | Penjual termasuk asuransi | Pembeli baru |",
  "| DDP | Di gudang pembeli | Penjual menanggung bea masuk | Barang bernilai tinggi |",
  "",
  "## 3. Alur Dokumen Ekspor",
  "",
  "```mermaid",
  "flowchart TD",
  '  A["Terima Purchase Order"] --> B{"L/C tersedia?"}',
  '  B -->|Ya| C["Siapkan B/L dan invoice"]',
  '  B -->|Tidak| D["Negosiasi T/T atau DP"]',
  '  C --> E["Ajukan PEB ke Bea Cukai"]',
  '  D --> E',
  '  E --> F["Pemeriksaan akhir"]',
  '  F --> G["Muat dan kirim"]',
  "```",
  "",
  "## 4. Data & Kutipan Penting",
  "",
  "- **B/L** adalah dokumen utama yang menentukan kepemilikan barang dan wajib diperiksa sebelum pembayaran. [02:15](https://youtu.be/incoterms01?t=135)",
  "- Perbedaan harga domestik dan ekspor bisa mencapai **12–18%** karena biaya logistik dan asuransi. [06:40](https://youtu.be/incoterms01?t=400)",
  "- Selalu cocokkan **HS Code** dengan PEB; kesalahan kode dapat menahan barang di pelabuhan. [11:05](https://youtu.be/incoterms01?t=665)",
  "",
  "## 5. Checklist Tindakan",
  "",
  "1. Tentukan Incoterm bersama pembeli dan tulis di kontrak.",
  "2. Siapkan invoice, packing list, B/L, dan sertifikat asal barang.",
  "3. Cocokkan HS Code dan nilai invoice sebelum mengajukan PEB.",
  "4. Simpan salinan dokumen pembayaran minimal 5 tahun.",
  "",
  "> Catatan: contoh di atas menggunakan skenario ekspor laut; untuk udara, dokumen AWB menggantikan B/L.",
].join("\n");

const BRIEF_SUMMARY = [
  "# Executive Brief: Incoterms",
  "",
  "## Core Thesis",
  "",
  "Kesalahan paling mahal dalam ekspor bukanlah harga barang, melainkan **pembagian risiko yang tidak jelas** dan dokumen yang tidak lengkap.",
  "",
  "## Key Pillars",
  "",
  "- **Pilih Incoterm sesuai kontrol logistik.** FOB aman untuk eksportir baru; DDP hanya jika bea masuk dapat dihitung. [03:10](https://youtu.be/incoterms01?t=190)",
  "- **Dokumen adalah uang.** B/L, invoice, dan PEB harus konsisten sebelum barang bergerak. [07:25](https://youtu.be/incoterms01?t=445)",
  "- **Hitung biaya sampai tujuan.** Asuransi dan kurs dapat mengubah margin 5–10%. [12:30](https://youtu.be/incoterms01?t=750)",
  "",
  "## Top 3 Actions",
  "",
  "1. Audit kontrak ekspor yang sedang berjalan.",
  "2. Buat checklist dokumen per shipment.",
  "3. Simulasikan total landed cost sebelum memberi harga.",
].join("\n");

const INCOTERMS_TRANSCRIPT = [
  "# Transcript: Panduan Ekspor: Incoterms & Dokumen",
  "",
  "## Pendahuluan",
  "",
  "**[00:00](https://youtu.be/incoterms01?t=0)** Hari ini kita akan membahas cara mengurus ekspor dari nol, mulai dari PO sampai barang keluar dari pelabuhan.",
  "",
  "**[02:15](https://youtu.be/incoterms01?t=135)** Dokumen pertama yang harus Anda pahami adalah Bill of Lading atau B/L. Dokumen ini bukan sekadar tanda terima, tetapi bukti kepemilikan barang.",
  "",
  "## Pembahasan",
  "",
  "**[06:40](https://youtu.be/incoterms01?t=400)** Harga domestik dan harga ekspor tidak bisa disamakan. Ada biaya logistik, asuransi, dan kurs yang membuat selisihnya bisa mencapai 12–18%.",
  "",
  "**[11:05](https://youtu.be/incoterms01?t=665)** HS Code harus cocok dengan PEB. Kalau salah, barang bisa tertahan dan Anda harus mengurus revisi dokumen.",
  "",
  "## Penutup",
  "",
  "**[14:20](https://youtu.be/incoterms01?t=860)** Kunci ekspor yang lancar adalah dokumen lengkap dan komunikasi yang jelas dengan pembeli.",
].join("\n");

const TECH_SUMMARY = [
  "# Designing Resilient Systems",
  "",
  "## Executive Summary",
  "",
  "Resilience comes from **bounded failure**, not from eliminating failure. The talk outlines a practical model: isolate blast radius, make retries idempotent, and observe the system from the user's perspective.",
  "",
  "## Key Ideas",
  "",
  "| Pattern | Purpose | Cost |",
  "|---|---|---|",
  "| Bulkhead | Isolate resource pools | Some idle capacity |",
  "| Idempotency key | Safe retries | Extra storage |",
  "| Backpressure | Protect downstream | Higher latency |",
  "",
  "## Code Sketch",
  "",
  "```python",
  "def handle(request):",
  "    key = request.headers['Idempotency-Key']",
  "    if cache.seen(key):",
  "        return cache.result(key)",
  "    return process_and_record(request, key)",
  "```",
  "",
  "## Quotes",
  "",
  "- “A timeout is a product decision, not just an infrastructure setting.” [08:12](https://youtu.be/resilient01?t=492)",
  "- “Retries without idempotency are just duplicated writes.” [14:48](https://youtu.be/resilient01?t=888)",
  "",
  "## Actions",
  "",
  "1. Add idempotency keys to every mutating endpoint.",
  "2. Define one user-visible SLO per critical path.",
  "3. Run a game day against the smallest failure domain.",
].join("\n");

const TECH_TRANSCRIPT = [
  "# Transcript: Designing Resilient Systems",
  "",
  "**[00:00](https://youtu.be/resilient01?t=0)** Today we are going to talk about resilience, but not in the marketing sense.",
  "",
  "**[08:12](https://youtu.be/resilient01?t=492)** A timeout is a product decision. If the user is willing to wait three seconds, your infrastructure budget is three seconds.",
  "",
  "**[14:48](https://youtu.be/resilient01?t=888)** Retries without idempotency are just duplicated writes with extra confidence.",
].join("\n");

const PERMIT_SUMMARY = [
  "# Cara Mengurus Izin Ekspor",
  "",
  "## Ringkasan",
  "",
  "Panduan langkah demi langkah untuk mendapatkan izin ekspor bagi UMKM, termasuk persiapan NIB, NPWP, dan dokumen kepabeanan.",
  "",
  "## Langkah Utama",
  "",
  "1. Pastikan NIB dan NPWP aktif.",
  "2. Daftarkan diri di portal kepabeanan.",
  "3. Siapkan dokumen produk dan HS Code.",
  "4. Ajukan izin dan tunggu verifikasi.",
  "",
  "## Catatan",
  "",
  "Proses dapat memakan waktu 3–7 hari kerja tergantung kelengkapan dokumen.",
].join("\n");

const PERMIT_FLOWCHART_PAYLOAD = {
  schema: 1,
  title: "Alur Verifikasi Izin Ekspor",
  subtitle: "PROSES PERIZINAN UMKM",
  direction: "LR",
  note: "Setiap dokumen diperiksa sebelum pengajuan dikirim.",
  nodes: [
    { id: "start", label: "Nasabah menyiapkan NIB", kind: "start_end", focal: true },
    { id: "docs", label: "Lengkapi dokumen ekspor", sublabel: "NPWP + HS CODE", kind: "step" },
    { id: "check", label: "Dokumen sudah lengkap?", kind: "decision" },
    { id: "fix", label: "Perbaiki berkas kurang", kind: "step" },
    { id: "submit", label: "Ajukan izin ke portal", kind: "step", focal: true },
    { id: "wait", label: "Verifikasi petugas", kind: "external" },
    { id: "done", label: "Izin ekspor terbit", kind: "start_end" },
  ],
  edges: [
    { from: "start", to: "docs" },
    { from: "docs", to: "check" },
    { from: "check", to: "submit", label: "lengkap" },
    { from: "check", to: "fix", label: "tidak lengkap", style: "dashed" },
    { from: "fix", to: "docs", label: "coba lagi" },
    { from: "submit", to: "wait" },
    { from: "wait", to: "done" },
  ],
};

const PERMIT_FLOWCHART_SUMMARY = [
  "# Summary: Cara Mengurus Izin Ekspor",
  "",
  "- **Title:** Cara Mengurus Izin Ekspor",
  "- **Channel:** Ekspor Indonesia",
  "- **Date:** 2026-11-15",
  "- **Source URL:** https://youtu.be/permit01",
  "- **Preset:** Editorial Flowchart [Flowchart]",
  "",
  "---",
  "",
  "<!-- yt-flowchart-preview:start -->",
  "",
  "## Alur Verifikasi Izin Ekspor",
  "",
  "*PROSES PERIZINAN UMKM*",
  "",
  "```mermaid",
  "flowchart TD",
  '    n1(["Nasabah menyiapkan NIB"])',
  '    n2["Lengkapi dokumen ekspor<br/>NPWP + HS CODE"]',
  '    n3{"Dokumen sudah lengkap?"}',
  '    n4["Perbaiki berkas kurang"]',
  '    n5["Ajukan izin ke portal"]',
  '    n6[["Verifikasi petugas"]]',
  '    n7(["Izin ekspor terbit"])',
  "    n1 --> n2",
  "    n2 --> n3",
  '    n3 -->|"LENGKAP"| n5',
  '    n3 -.->|"TIDAK LENGKAP"| n4',
  '    n4 -->|"COBA LAGI"| n2',
  "    n5 --> n6",
  "    n6 --> n7",
  "    classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;",
  "    class n1,n5 focal;",
  "```",
  "",
  "> Setiap dokumen diperiksa sebelum pengajuan dikirim.",
  "",
  "<!-- yt-flowchart-preview:end -->",
  "",
  "<details>",
  "<summary>Flowchart Source (YT-Transcript)</summary>",
  "",
  "```yt-flowchart-json",
  ...JSON.stringify([PERMIT_FLOWCHART_PAYLOAD], null, 2).split("\n"),
  "```",
  "",
  "</details>",
].join("\n");

const PERMIT_TRANSCRIPT = [
  "# Transcript: Cara Mengurus Izin Ekspor",
  "",
  "**[00:00](https://youtu.be/permit01?t=0)** Sebelum ekspor, pastikan badan usaha Anda sudah memiliki NIB dan NPWP yang aktif.",
  "",
  "**[03:20](https://youtu.be/permit01?t=200)** Setelah itu, daftar di portal kepabeanan dan siapkan HS Code untuk produk Anda.",
  "",
  "**[07:10](https://youtu.be/permit01?t=430)** Verifikasi biasanya memakan waktu tiga sampai tujuh hari kerja.",
].join("\n");

const LEGACY_TRANSCRIPT = [
  "# Legacy Workflow Live Session",
  "",
  "**[00:00](https://youtu.be/legacy001?t=0)** This recording predates the v1.1 layout, so it lives directly under the channel folder.",
  "",
  "**[05:30](https://youtu.be/legacy001?t=330)** We walk through the old export flow and the manual handoff between tools.",
  "",
  "**[12:15](https://youtu.be/legacy001?t=735)** The key lesson still applies: keep the transcript beside the assets.",
].join("\n");

const MEETING_TRANSCRIPT = [
  "# Weekly Sync Ops Review",
  "",
  "## Details",
  "",
  "- **Date:** 2026-12-12",
  "- **Mode:** Meeting",
  "- **Participants:** Pak Vincent, Mbak Wulan, Rafli",
  "- **STT:** gemini (gemini-3.8-flash)",
  "- **Duration:** 42:10",
  "",
  "## Transcript",
  "",
  "[00:00] **[Speaker 1]**: Selamat pagi semua, kita mulai dengan review Q4.",
  "",
  "[00:42] **[Speaker 2]**: Stok gudang aman, tapi pengiriman minggu depan perlu prioritas.",
  "",
  "[02:15] **[Speaker 1]**: Oke, Rafli tolong siapkan deck untuk klien sebelum tanggal 15.",
  "",
  "[03:04] **[Speaker 3]**: Siap, saya kirim draft-nya hari Senin.",
].join("\n");

const MEETING_MOM = [
  "# Summary: Weekly Sync Ops Review",
  "",
  "- **Title:** Weekly Sync Ops Review",
  "- **Channel:** Meetings",
  "- **Date:** 2026-12-12",
  "- **Mode:** Meeting",
  "- **Participants:** Pak Vincent, Mbak Wulan, Rafli",
  "- **Preset:** Minutes of Meeting (MoM) [MoM]",
  "",
  "---",
  "",
  "## Executive Summary",
  "",
  "The team reviewed Q4 warehouse stock and agreed to prioritize next week's shipments while preparing the client deck before 15 December.",
  "",
  "## Key Takeaways",
  "",
  "- Warehouse stock is healthy for the current quarter.",
  "- Next week's shipments take priority over routine restocking.",
  "- The client deck must be ready before 15 December.",
  "",
  "## Key Decisions",
  "",
  "- Prioritize next week's shipments (Pak Vincent).",
  "- Rafli owns the client deck (Pak Vincent).",
  "",
  "## Action Items",
  "",
  "| Task | PIC / Owner | Deadline | Status/Notes |",
  "|---|---|---|---|",
  "| Prepare the client deck | Rafli | 2026-12-15 | Draft due Monday |",
  "| Re-sequence next week's shipments | Mbak Wulan | 2026-12-13 | Ops board updated |",
  "",
  "## Open Questions & Risks",
  "",
  "- Courier capacity during the holiday peak remains unconfirmed.",
].join("\n");

export const LIBRARY_ITEMS: LibraryItem[] = [
  {
    id: "incoterms01",
    title: "Panduan Ekspor: Incoterms & Dokumen",
    channel: "Ekspor Indonesia",
    date: "2026-11-28",
    url: "https://youtu.be/incoterms01",
    video_id: "incoterms01",
    transcript_path: "mock://Ekspor Indonesia/Transcript/2026-11-28 - Panduan Ekspor.md",
    thumbnail_path: "mock://Ekspor Indonesia/assets/incoterms01.jpg",
    summaries: [
      {
        preset_tag: "Exhaustive",
        md_path: "mock://Ekspor Indonesia/Summary/2026-11-28 - Panduan Ekspor [Exhaustive].md",
        pdf_path: "mock://Ekspor Indonesia/Summary/2026-11-28 - Panduan Ekspor [Exhaustive].pdf",
        mtime: 1795800000,
      },
      {
        preset_tag: "Brief",
        md_path: "mock://Ekspor Indonesia/Summary/2026-11-28 - Panduan Ekspor [Brief].md",
        pdf_path: null,
        mtime: 1795803600,
      },
    ],
    updated_at: 1795803600,
  },
  {
    id: "resilient01",
    title: "Designing Resilient Systems",
    channel: "Tech Talks",
    date: "2026-11-20",
    url: "https://youtu.be/resilient01",
    video_id: "resilient01",
    transcript_path: "mock://Tech Talks/Transcript/2026-11-20 - Designing Resilient Systems.md",
    thumbnail_path: "mock://Tech Talks/assets/resilient01.jpg",
    summaries: [
      {
        preset_tag: "Exhaustive",
        md_path: "mock://Tech Talks/Summary/2026-11-20 - Designing Resilient Systems [Exhaustive].md",
        pdf_path: "mock://Tech Talks/Summary/2026-11-20 - Designing Resilient Systems [Exhaustive].pdf",
        mtime: 1795100000,
      },
      {
        preset_tag: "Study Notes",
        md_path: "mock://Tech Talks/Summary/2026-11-20 - Designing Resilient Systems [Study Notes].md",
        pdf_path: null,
        mtime: 1795101000,
      },
    ],
    updated_at: 1795101000,
  },
  {
    id: "permit01",
    title: "Cara Mengurus Izin Ekspor",
    channel: "Ekspor Indonesia",
    date: "2026-11-15",
    url: "https://youtu.be/permit01",
    video_id: "permit01",
    transcript_path: "mock://Ekspor Indonesia/Transcript/2026-11-15 - Cara Mengurus Izin Ekspor.md",
    thumbnail_path: "mock://Ekspor Indonesia/assets/permit01.jpg",
    summaries: [
      {
        preset_tag: "Flowchart",
        md_path: "mock://Ekspor Indonesia/Summary/2026-11-15 - Cara Mengurus Izin Ekspor [Flowchart].md",
        pdf_path: null,
        mtime: 1794802000,
      },
    ],
    updated_at: 1794802000,
  },
  {
    id: "legacy001",
    title: "Legacy Workflow Live Session",
    channel: "Archive Channel",
    date: "2025-12-01",
    url: "https://youtu.be/legacy001",
    video_id: "legacy001",
    transcript_path: "mock://Archive Channel/2025-12-01 - Legacy Workflow Live Session.md",
    thumbnail_path: null,
    summaries: [],
    updated_at: 1764500000,
  },
  {
    id: "path-weekly-sync",
    title: "Weekly Sync Ops Review",
    channel: "Meetings",
    date: "2026-12-12",
    url: "",
    video_id: "",
    transcript_path:
      "mock://_Meetings/2026-12-12_Weekly Sync Ops Review/Transcript/Weekly Sync Ops Review.md",
    thumbnail_path: null,
    summaries: [
      {
        preset_tag: "meeting_mom",
        md_path:
          "mock://_Meetings/2026-12-12_Weekly Sync Ops Review/Summary/Weekly Sync Ops Review_meeting_mom.md",
        pdf_path: null,
        mtime: 1797000000,
      },
    ],
    updated_at: 1797000000,
  },
];

export const DOCUMENTS: Record<string, string> = {
  "mock://Ekspor Indonesia/Transcript/2026-11-28 - Panduan Ekspor.md": INCOTERMS_TRANSCRIPT,
  "mock://Ekspor Indonesia/Summary/2026-11-28 - Panduan Ekspor [Exhaustive].md": INCOTERMS_SUMMARY,
  "mock://Ekspor Indonesia/Summary/2026-11-28 - Panduan Ekspor [Brief].md": BRIEF_SUMMARY,
  "mock://Tech Talks/Transcript/2026-11-20 - Designing Resilient Systems.md": TECH_TRANSCRIPT,
  "mock://Tech Talks/Summary/2026-11-20 - Designing Resilient Systems [Exhaustive].md": TECH_SUMMARY,
  "mock://Tech Talks/Summary/2026-11-20 - Designing Resilient Systems [Study Notes].md": TECH_SUMMARY,
  "mock://Ekspor Indonesia/Transcript/2026-11-15 - Cara Mengurus Izin Ekspor.md": PERMIT_TRANSCRIPT,
  "mock://Ekspor Indonesia/Summary/2026-11-15 - Cara Mengurus Izin Ekspor [Exhaustive].md": PERMIT_SUMMARY,
  "mock://Ekspor Indonesia/Summary/2026-11-15 - Cara Mengurus Izin Ekspor [Flowchart].md": PERMIT_FLOWCHART_SUMMARY,
  "mock://Archive Channel/2025-12-01 - Legacy Workflow Live Session.md": LEGACY_TRANSCRIPT,
  "mock://_Meetings/2026-12-12_Weekly Sync Ops Review/Transcript/Weekly Sync Ops Review.md":
    MEETING_TRANSCRIPT,
  "mock://_Meetings/2026-12-12_Weekly Sync Ops Review/Summary/Weekly Sync Ops Review_meeting_mom.md":
    MEETING_MOM,
};

export const MOCK_TRANSCRIPTS: TranscriptItem[] = LIBRARY_ITEMS.filter(
  (item) => item.transcript_path,
).map((item) => ({
  path: item.transcript_path as string,
  title: item.title,
  channel: item.channel,
  date: item.date,
}));

export const DEMO_PLAYLIST_VIDEOS: WatchVideo[] = [
  {
    video_id: "newvideo001",
    title: "Agentic Workflows, Explained — Patterns That Ship",
    url: "https://www.youtube.com/watch?v=newvideo001",
    channel: "Tech Talks",
    duration_sec: 754,
    upload_date: "2026-12-10",
  },
  {
    video_id: "newvideo002",
    title: "Local-First Apps Without the Sync Headache",
    url: "https://www.youtube.com/watch?v=newvideo002",
    channel: "Tech Talks",
    duration_sec: 1123,
    upload_date: "2026-12-09",
  },
  {
    video_id: "newvideo003",
    title: "Designing Resilient Systems (Live Session)",
    url: "https://www.youtube.com/watch?v=newvideo003",
    channel: "Tech Talks",
    duration_sec: 2410,
    upload_date: "2026-12-08",
  },
];

export const DEMO_CHANNEL_VIDEOS: WatchVideo[] = [
  {
    video_id: "chanvid0001",
    title: "Why Offline-First Beats Cloud Sync for Creators",
    url: "https://www.youtube.com/watch?v=chanvid0001",
    channel: "Tech Talks",
    duration_sec: 486,
    upload_date: "2026-12-11",
  },
  {
    video_id: "chanvid0002",
    title: "Shipping a Portable Windows App, Start to Finish",
    url: "https://www.youtube.com/watch?v=chanvid0002",
    channel: "Tech Talks",
    duration_sec: 1502,
    upload_date: "2026-12-07",
  },
];

export const DEFAULT_WATCHLIST: WatchItem[] = [
  {
    id: "wl-demo-playlist",
    label: "AI Deep Dives",
    url: "https://www.youtube.com/playlist?list=PLdemoAI123456",
    kind: "playlist",
    max_items: 25,
    enabled: true,
    last_checked_at: "2026-12-10T09:30:00+00:00",
    last_new_count: 3,
    dismissed_video_ids: ["dismissed01"],
    new_videos: DEMO_PLAYLIST_VIDEOS,
  },
  {
    id: "wl-demo-channel",
    label: "@TechTalks",
    url: "https://www.youtube.com/@TechTalks/videos",
    kind: "channel",
    max_items: 25,
    enabled: true,
    last_checked_at: "",
    last_new_count: 0,
    dismissed_video_ids: [],
    new_videos: [],
  },
];

export function presetById(presets: Preset[], id: string): Preset {
  return presets.find((preset) => preset.id === id) ?? presets[0];
}

export function summaryTag(summary: { preset_tag: string }): string {
  return summary.preset_tag || "Summary";
}
