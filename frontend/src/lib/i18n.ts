/**
 * v1.12.0 Wave 1 dual-language core (`EN` <-> `ID`).
 *
 * Single source of truth for interface strings on the Wave 1 surfaces
 * (Rail, App shell, Meta-Summary modal, Settings -> Engine & Appearance,
 * common actions/toasts, stage labels and bridge error codes).
 *
 * `ui_language` switches ONLY the application interface. It must never be
 * used for preset `file_tag`s, built-in `system_prompt`s, or the language of
 * transcript/summary output (those stay content-driven, e.g. the
 * Meta-Summary modal's own output-language selector).
 */

import type { UiLanguage } from "./types";

export type { UiLanguage };

export const UI_LANGUAGES: UiLanguage[] = ["en", "id"];

export function normalizeUiLanguage(value: unknown): UiLanguage {
  if (typeof value === "string") {
    const lowered = value.trim().toLowerCase();
    if (lowered === "en" || lowered === "id") return lowered;
  }
  return "en";
}

const EN = {
  common: {
    cancel: "Cancel",
    close: "Close",
    retry: "Retry",
    dismiss: "Dismiss",
    somethingWentWrong: "Something went wrong. Please try again.",
  },
  rail: {
    workspace: "Workspace",
    expandRail: "Expand Rail",
    collapseRail: "Collapse Rail",
    navBatch: "YouTube Batch",
    navLive: "Live Recorder",
    navImport: "Import Media",
    navManual: "Manual Summarize",
    navWatchlist: "Watchlist",
    library: "Library",
    searchLibrary: "Search library",
    filterByChannel: "Filter by channel",
    allChannels: "All",
    emptyLibrary: "Your library is empty.",
    startYouTubeBatch: "Start a YouTube batch",
    updateAvailable: "v{{version}} available",
    updateAvailableAria:
      "Update available: version {{version}}. Open App Updates in Settings.",
    activeJob: "Active job",
    paused: "Paused",
    switchToLight: "Switch to Light",
    switchToDark: "Switch to Dark",
    openOutputFolder: "Open Output folder",
    settings: "Settings",
    exportPdf: "Export PDF",
    exportHtml: "Export HTML",
    noSummaryToExport: "No summary to export yet",
    exportStarted: "{{kind}} export started",
    couldNotStartExport: "Could not start the {{kind}} export",
    recoverySingular: "{{count}} interrupted recording to recover",
    recoveryPlural: "{{count}} interrupted recordings to recover",
    languageSwitcher: "Interface language",
    toggleLanguage: "Switch interface language",
    language: "Language",
  },
  app: {
    loadingWorkspace: "Loading YT Studio workspace…",
    couldNotLoadWorkspace: "Could not load the workspace",
    couldNotLoadWorkspaceFallback: "Could not load the workspace.",
    metaSummaryCount: "Meta-Summary ({{count}})",
    clipboardEmpty: "Clipboard is empty or unavailable",
    logCopied: "Activity log copied",
    logCopyFailed: "Could not copy the log",
    updateAvailable: "Update available",
    viewRelease: "View release",
    dismissUpdateNotification: "Dismiss update notification",
    couldNotOpenRelease: "Could not open the release page",
    couldNotDismissUpdate: "Could not dismiss this update",
    couldNotOpenFolder: "Could not open the result folder",
    couldNotStartBatch: "Could not start the batch",
    batchFinished: "Batch finished",
    summaryFinished: "Summary finished",
    metaFinished: "Meta-Summary finished",
    recordingTranscribed: "Recording transcribed",
    resultsReady: "Results are ready in the output folder",
    openDocument: "Open Document",
    openFolder: "Open Folder",
  },
  settingsGeneral: {
    title: "Engine & appearance",
    subtitle: "Portable maintenance, theme and interface language.",
    uiLanguage: "UI Language",
    uiLanguageEnglish: "English",
    uiLanguageIndonesian: "Bahasa Indonesia",
    uiLanguageHint:
      "Changes only the app interface language — not transcript or summary output language.",
    theme: "Theme",
    dark: "Dark",
    light: "Light",
    ytdlpVersion: "yt-dlp version",
    checkAndUpdate: "Check & Update",
    updateRequested: "Update requested — watch the live pipeline.",
    updateFailed: "Update failed",
    checking: "Checking…",
    installed: "Installed",
    systemPath: "System PATH",
    notInstalled: "Not Installed",
    audioEngine: "Audio Engine (ffmpeg)",
    ffmpegNotFound: "ffmpeg not found",
    ffmpegSidecar:
      "On-demand sidecar for meeting and local media transcription. Installs into bin/ and is never bundled in the portable ZIP.",
    reinstall: "Reinstall",
    downloadAudioEngine: "Download Audio Engine",
    downloadingAudioEngine: "Requesting the audio engine download…",
    couldNotStartAudioEngine: "Could not start the audio engine download",
    appUpdates: "App Updates",
    appUpdatesHint:
      "Checks GitHub Releases for a newer version. Nothing is downloaded or installed automatically — the release page opens in your browser.",
    checkForUpdates: "Check for Updates",
    couldNotCheckUpdates: "Could not check for updates",
    updateAvailableBadge: "Update available: v{{version}}",
    upToDate: "Up to date",
    checkFailed: "Check failed",
    viewGithubRelease: "View GitHub release",
    notCheckedYet: "Not checked yet this session.",
    checkOnStartup: "Check for updates on startup",
    checkOnStartupHint:
      "Silent when offline; dismissing a version hides its banner until a newer one ships.",
    couldNotOpenRelease: "Could not open the release page",
    portableNoteStart: "WebView2 profile and cache live in",
    portableNoteMid: "beside the executable. Config, prompts, archive, output and",
    portableNoteEnd:
      "never touch %APPDATA%, LocalAppData, ProgramData or the registry.",
  },
  meta: {
    title: "Meta-Summary Studio",
    subtitle:
      "Synthesize 2-10 sources into one cited document. Off-topic and music sources are triaged into Skipped & Outlier Sources, never forced into the synthesis.",
    modes: {
      master_guide: {
        label: "Master Guide",
        description:
          "Executive summary, thematic synthesis, and unique takeaways across all sources.",
      },
      comparison_matrix: {
        label: "Comparison Matrix",
        description:
          "Side-by-side criteria, pros/cons, best-for guidance, and a final verdict.",
      },
      actionable_playbook: {
        label: "Actionable Playbook / SOP",
        description:
          "Goal and prerequisites, ordered steps, common pitfalls, and a ready-to-use checklist.",
      },
      consensus_debate: {
        label: "Consensus vs. Debate",
        description:
          "Strong consensus, conflicts and version differences, and unverified claims.",
      },
      study_qa: {
        label: "Study / Q&A Pack",
        description:
          "Core concepts explained, a cross-source glossary, and practice Q&A with cited answers.",
      },
    },
    warnings: {
      music: "Music / Lyrics",
      tooShort: "Too Short",
      duplicate: "Duplicate",
      summaryOnly: "Summary Only",
    },
    strategyDirect: "Direct Synthesis",
    strategyMapReduce: "2-Pass Map-Reduce",
    uncheckFlagged: "Uncheck flagged",
    uncheckFlaggedCount: "Uncheck flagged ({{count}})",
    flaggedCalloutTitle: "Some sources need review",
    flaggedCalloutHint:
      "Music, lyrics, and too-short sources are flagged. Uncheck them to keep only sources ready for synthesis.",
    focusTopicHint: "Helps exclude off-topic or music tracks automatically",
    advancedOptions: "Advanced options",
    sourcesWord: "sources",
    tokensWord: "tokens",
    wordsWord: "words",
    charsWord: "chars",
    outputLanguageId: "Bahasa Indonesia",
    outputLanguageEn: "English",
    generate: "Generate Meta-Summary",
    cancel: "Cancel",
    synthesize: "Synthesize…",
    select: "Select",
    clear: "Clear",
    close: "Close",
    metaSummaryCount: "Meta-Summary ({{count}})",
    selectedCount: "{{count}} / {{max}} selected",
    stageLabels: {
      preparing: "Preparing",
      analyzing_source: "Analyzing source",
      synthesizing: "Synthesizing",
      finalizing: "Finalizing",
      done: "Done",
      cancelled: "Cancelled",
      error: "Error",
    },
    genericError: "Something went wrong while preparing the meta-summary.",
    provenanceTitle: "Sources & provenance",
    synthesizedFrom: "Synthesized from {{count}} sources",
    modeLabel: "Mode",
    focusTopic: "Focus topic",
    focusTopicPlaceholder: "Optional anchor — e.g. export documents for a first shipment",
    customInstructions: "Custom instructions",
    customInstructionsPlaceholder: "Optional extra guidance for the synthesis…",
    titleOptional: "Title (optional)",
    outputLanguage: "Output language",
    outputLanguageAuto: "Auto",
    strategy: "Strategy",
    sourceCount: "Sources",
    sourcesTitle: "Sources",
    preflightTitle: "Source check",
    checkingSources: "Checking sources…",
    generating: "Generating meta-summary…",
    doneMessage: "Meta-summary ready.",
    cancelledMessage: "Meta-summary generation cancelled. No file was written.",
    metaBadge: "Meta",
    metaDisabledHint: "Meta-summaries cannot be used as meta-summary sources.",
  },
  stageLabels: {
    resolving: "Resolving queue",
    downloading: "Downloading captions",
    extracting_audio: "Extracting audio",
    transcribing: "Transcribing audio",
    saving_transcript: "Saving transcript",
    parsing: "Building transcript",
    summarizing: "Summarizing",
    exporting_pdf: "Exporting PDF",
    exporting_html: "Exporting HTML",
    exporting_bundle: "Exporting bundle",
    exporting_obsidian: "Exporting to Obsidian",
    exporting_notion: "Exporting to Notion",
    syncing_watchlist: "Checking watched sources",
    installing_ffmpeg: "Installing audio engine",
    installing_whisper: "Installing local whisper engine",
    downloading_whisper_model: "Downloading whisper model",
    cooldown: "Anti-429 cooldown",
    preparing: "Preparing meta-summary",
    analyzing_source: "Analyzing source",
    synthesizing: "Synthesizing meta-summary",
    finalizing: "Finalizing meta-summary",
    done: "Done",
    cancelled: "Cancelled",
    error: "Error",
  },
  bridgeErrors: {
    BUSY: "Another job is already running. Wait for it to finish, then try again.",
    INVALID_INPUT: "Some input is invalid. Check the highlighted fields and try again.",
    NOT_FOUND: "The requested item could not be found.",
    PATH_DENIED: "That path is outside the folders the app is allowed to use.",
    PROVIDER_NOT_CONFIGURED: "The AI provider is not configured yet. Add a key in Settings.",
    VAULT_LOCKED:
      "That key is locked to another Windows PC or user. Re-enter it in Settings.",
    NETWORK_ERROR: "A network error occurred. Check your connection and try again.",
    WRITE_FAILED:
      "Could not save the language setting. Check that the app folder is writable, then try again.",
    META_TOO_FEW_SOURCES: "Select at least 2 sources to synthesize.",
    META_TOO_MANY_SOURCES: "Select at most 10 sources to synthesize.",
    META_TOO_MANY_DUPLICATES: "Each source can only be selected once.",
    META_SOURCE_NOT_FOUND: "One of the selected sources could not be found in the library.",
    META_INVALID_SOURCE_TYPE: "A meta-summary cannot be used as a meta-summary source.",
    META_NO_USABLE_CONTENT: "None of the selected sources has usable content yet.",
    META_INVALID_MODE: "Pick a valid synthesis mode.",
    META_CANCELLED: "Meta-summary generation was cancelled.",
    META_PROVIDER_ERROR:
      "The AI provider could not complete the request. Check Settings and try again.",
  },
};

export type UiDictionary = typeof EN;

const ID: UiDictionary = {
  common: {
    cancel: "Batal",
    close: "Tutup",
    retry: "Coba Lagi",
    dismiss: "Abaikan",
    somethingWentWrong: "Terjadi kesalahan. Silakan coba lagi.",
  },
  rail: {
    workspace: "Ruang Kerja",
    expandRail: "Perluas Rail",
    collapseRail: "Ciutkan Rail",
    navBatch: "Batch YouTube",
    navLive: "Perekam Langsung",
    navImport: "Impor Media",
    navManual: "Ringkasan Manual",
    navWatchlist: "Daftar Pantauan",
    library: "Pustaka",
    searchLibrary: "Cari di pustaka",
    filterByChannel: "Filter kanal",
    allChannels: "Semua",
    emptyLibrary: "Pustaka Anda kosong.",
    startYouTubeBatch: "Mulai batch YouTube",
    updateAvailable: "v{{version}} tersedia",
    updateAvailableAria:
      "Pembaruan tersedia: versi {{version}}. Buka Pembaruan Aplikasi di Pengaturan.",
    activeJob: "Pekerjaan aktif",
    paused: "Jeda",
    switchToLight: "Beralih ke Terang",
    switchToDark: "Beralih ke Gelap",
    openOutputFolder: "Buka folder Output",
    settings: "Pengaturan",
    exportPdf: "Ekspor PDF",
    exportHtml: "Ekspor HTML",
    noSummaryToExport: "Belum ada ringkasan untuk diekspor",
    exportStarted: "Ekspor {{kind}} dimulai",
    couldNotStartExport: "Tidak dapat memulai ekspor {{kind}}",
    recoverySingular: "{{count}} rekaman terinterupsi untuk dipulihkan",
    recoveryPlural: "{{count}} rekaman terinterupsi untuk dipulihkan",
    languageSwitcher: "Bahasa antarmuka",
    toggleLanguage: "Ganti bahasa antarmuka",
    language: "Bahasa",
  },
  app: {
    loadingWorkspace: "Memuat ruang kerja YT Studio…",
    couldNotLoadWorkspace: "Tidak dapat memuat ruang kerja",
    couldNotLoadWorkspaceFallback: "Tidak dapat memuat ruang kerja.",
    metaSummaryCount: "Ringkasan Meta ({{count}})",
    clipboardEmpty: "Clipboard kosong atau tidak tersedia",
    logCopied: "Log aktivitas disalin",
    logCopyFailed: "Tidak dapat menyalin log",
    updateAvailable: "Pembaruan tersedia",
    viewRelease: "Lihat rilis",
    dismissUpdateNotification: "Tutup notifikasi pembaruan",
    couldNotOpenRelease: "Tidak dapat membuka halaman rilis",
    couldNotDismissUpdate: "Tidak dapat menutup pembaruan ini",
    couldNotOpenFolder: "Tidak dapat membuka folder hasil",
    couldNotStartBatch: "Tidak dapat memulai batch",
    batchFinished: "Batch selesai",
    summaryFinished: "Ringkasan selesai",
    metaFinished: "Ringkasan Meta selesai",
    recordingTranscribed: "Rekaman ditranskripsikan",
    resultsReady: "Hasil siap di folder output",
    openDocument: "Buka Dokumen",
    openFolder: "Buka Folder",
  },
  settingsGeneral: {
    title: "Engine & Tampilan",
    subtitle: "Pemeliharaan portabel, tema, dan bahasa antarmuka.",
    uiLanguage: "Bahasa Antarmuka",
    uiLanguageEnglish: "English",
    uiLanguageIndonesian: "Bahasa Indonesia",
    uiLanguageHint:
      "Hanya mengubah bahasa antarmuka aplikasi — bukan bahasa output transkrip atau ringkasan.",
    theme: "Tema",
    dark: "Gelap",
    light: "Terang",
    ytdlpVersion: "Versi yt-dlp",
    checkAndUpdate: "Periksa & Perbarui",
    updateRequested: "Pembaruan diminta — pantau pipeline langsung.",
    updateFailed: "Pembaruan gagal",
    checking: "Memeriksa…",
    installed: "Terpasang",
    systemPath: "PATH Sistem",
    notInstalled: "Belum Terpasang",
    audioEngine: "Mesin Audio (ffmpeg)",
    ffmpegNotFound: "ffmpeg tidak ditemukan",
    ffmpegSidecar:
      "Sidecar sesuai permintaan untuk transkripsi rapat dan media lokal. Terpasang ke bin/ dan tidak pernah disertakan dalam ZIP portabel.",
    reinstall: "Pasang Ulang",
    downloadAudioEngine: "Unduh Mesin Audio",
    downloadingAudioEngine: "Meminta unduhan mesin audio…",
    couldNotStartAudioEngine: "Tidak dapat memulai unduhan mesin audio",
    appUpdates: "Pembaruan Aplikasi",
    appUpdatesHint:
      "Memeriksa Rilis GitHub untuk versi yang lebih baru. Tidak ada yang diunduh atau dipasang otomatis — halaman rilis terbuka di browser Anda.",
    checkForUpdates: "Periksa Pembaruan",
    couldNotCheckUpdates: "Tidak dapat memeriksa pembaruan",
    updateAvailableBadge: "Pembaruan tersedia: v{{version}}",
    upToDate: "Sudah versi terbaru",
    checkFailed: "Pemeriksaan gagal",
    viewGithubRelease: "Lihat rilis GitHub",
    notCheckedYet: "Belum diperiksa pada sesi ini.",
    checkOnStartup: "Periksa pembaruan saat mulai",
    checkOnStartupHint:
      "Senyap saat offline; menutup suatu versi menyembunyikan banner-nya sampai versi yang lebih baru terbit.",
    couldNotOpenRelease: "Tidak dapat membuka halaman rilis",
    portableNoteStart: "Profil dan cache WebView2 berada di",
    portableNoteMid: "di samping executable. Config, prompt, arsip, output, dan",
    portableNoteEnd: "tidak pernah menyentuh %APPDATA%, LocalAppData, ProgramData, atau registri.",
  },
  meta: {
    title: "Studio Ringkasan Meta",
    subtitle:
      "Sintesiskan 2-10 sumber menjadi satu dokumen bersitasi. Sumber di luar topik dan musik dipilah ke Sumber Dilewati & Outlier, tidak pernah dipaksakan masuk sintesis.",
    modes: {
      master_guide: {
        label: "Panduan Utama",
        description: "Ringkasan eksekutif, sintesis tematik, dan poin unik dari semua sumber.",
      },
      comparison_matrix: {
        label: "Matriks Perbandingan",
        description:
          "Kriteria berdampingan, kelebihan/kekurangan, paling cocok untuk, dan kesimpulan akhir.",
      },
      actionable_playbook: {
        label: "Playbook Aksi / SOP",
        description: "Tujuan dan prasyarat, langkah terurut, kesalahan umum, dan checklist siap pakai.",
      },
      consensus_debate: {
        label: "Konsensus vs. Debat",
        description:
          "Konsensus kuat, konflik dan perbedaan versi, serta klaim yang belum terverifikasi.",
      },
      study_qa: {
        label: "Paket Belajar / T&J",
        description:
          "Konsep inti yang dijelaskan, glosarium lintas sumber, dan latihan T&J bersitasi.",
      },
    },
    warnings: {
      music: "Musik / Lirik",
      tooShort: "Terlalu Pendek",
      duplicate: "Duplikat",
      summaryOnly: "Dari Ringkasan",
    },
    strategyDirect: "Sintesis Langsung",
    strategyMapReduce: "Map-Reduce 2 Tahap",
    uncheckFlagged: "Batalkan yang ditandai",
    uncheckFlaggedCount: "Batalkan yang ditandai ({{count}})",
    flaggedCalloutTitle: "Beberapa sumber perlu diperiksa",
    flaggedCalloutHint:
      "Musik, lirik, dan sumber terlalu pendek ditandai. Batalkan centangnya agar hanya sumber yang siap disintesis yang tersisa.",
    focusTopicHint: "Membantu mengecualikan trek di luar topik atau musik secara otomatis",
    advancedOptions: "Opsi lanjutan",
    sourcesWord: "sumber",
    tokensWord: "token",
    wordsWord: "kata",
    charsWord: "karakter",
    outputLanguageId: "Bahasa Indonesia",
    outputLanguageEn: "English",
    generate: "Buat Ringkasan Meta",
    cancel: "Batal",
    synthesize: "Sintesiskan…",
    select: "Pilih",
    clear: "Bersihkan",
    close: "Tutup",
    metaSummaryCount: "Ringkasan Meta ({{count}})",
    selectedCount: "{{count}} / {{max}} dipilih",
    stageLabels: {
      preparing: "Menyiapkan",
      analyzing_source: "Menganalisis sumber",
      synthesizing: "Menyintesis",
      finalizing: "Menyelesaikan",
      done: "Selesai",
      cancelled: "Dibatalkan",
      error: "Gagal",
    },
    genericError: "Terjadi kesalahan saat menyiapkan ringkasan meta.",
    provenanceTitle: "Sumber & Provenans",
    synthesizedFrom: "Disintesis dari {{count}} sumber",
    modeLabel: "Mode",
    focusTopic: "Topik fokus",
    focusTopicPlaceholder: "Jangkar opsional — mis. dokumen ekspor untuk pengiriman pertama",
    customInstructions: "Instruksi tambahan",
    customInstructionsPlaceholder: "Panduan tambahan opsional untuk sintesis…",
    titleOptional: "Judul (opsional)",
    outputLanguage: "Bahasa output",
    outputLanguageAuto: "Otomatis",
    strategy: "Strategi",
    sourceCount: "Sumber",
    sourcesTitle: "Sumber",
    preflightTitle: "Pemeriksaan sumber",
    checkingSources: "Memeriksa sumber…",
    generating: "Membuat ringkasan meta…",
    doneMessage: "Ringkasan meta siap.",
    cancelledMessage: "Pembuatan ringkasan meta dibatalkan. Tidak ada file yang ditulis.",
    metaBadge: "Meta",
    metaDisabledHint: "Ringkasan meta tidak dapat dipakai sebagai sumber ringkasan meta.",
  },
  stageLabels: {
    resolving: "Memproses antrean",
    downloading: "Mengunduh caption",
    extracting_audio: "Mengekstrak audio",
    transcribing: "Transkripsi audio",
    saving_transcript: "Menyimpan transkrip",
    parsing: "Menyusun transkrip",
    summarizing: "Meringkas",
    exporting_pdf: "Mengekspor PDF",
    exporting_html: "Mengekspor HTML",
    exporting_bundle: "Mengekspor paket",
    exporting_obsidian: "Mengekspor ke Obsidian",
    exporting_notion: "Mengekspor ke Notion",
    syncing_watchlist: "Memeriksa sumber pantauan",
    installing_ffmpeg: "Memasang mesin audio",
    installing_whisper: "Memasang mesin whisper lokal",
    downloading_whisper_model: "Mengunduh model whisper",
    cooldown: "Jeda anti-429",
    preparing: "Menyiapkan ringkasan meta",
    analyzing_source: "Menganalisis sumber",
    synthesizing: "Menyintesis ringkasan meta",
    finalizing: "Menyelesaikan ringkasan meta",
    done: "Selesai",
    cancelled: "Dibatalkan",
    error: "Gagal",
  },
  bridgeErrors: {
    BUSY: "Pekerjaan lain sedang berjalan. Tunggu selesai, lalu coba lagi.",
    INVALID_INPUT: "Ada input yang tidak valid. Periksa kolom yang ditandai lalu coba lagi.",
    NOT_FOUND: "Item yang diminta tidak dapat ditemukan.",
    PATH_DENIED: "Path itu berada di luar folder yang boleh dipakai aplikasi.",
    PROVIDER_NOT_CONFIGURED: "Penyedia AI belum dikonfigurasi. Tambahkan kunci di Pengaturan.",
    VAULT_LOCKED:
      "Kunci itu terkunci ke PC atau pengguna Windows lain. Masukkan ulang di Pengaturan.",
    NETWORK_ERROR: "Terjadi kesalahan jaringan. Periksa koneksi Anda lalu coba lagi.",
    WRITE_FAILED:
      "Tidak dapat menyimpan pengaturan bahasa. Periksa izin tulis folder aplikasi, lalu coba lagi.",
    META_TOO_FEW_SOURCES: "Pilih minimal 2 sumber untuk disintesis.",
    META_TOO_MANY_SOURCES: "Pilih maksimal 10 sumber untuk disintesis.",
    META_TOO_MANY_DUPLICATES: "Setiap sumber hanya boleh dipilih satu kali.",
    META_SOURCE_NOT_FOUND: "Salah satu sumber yang dipilih tidak ditemukan di pustaka.",
    META_INVALID_SOURCE_TYPE: "Ringkasan meta tidak dapat dipakai sebagai sumber ringkasan meta.",
    META_NO_USABLE_CONTENT: "Belum ada sumber terpilih yang memiliki isi yang dapat dipakai.",
    META_INVALID_MODE: "Pilih mode sintesis yang valid.",
    META_CANCELLED: "Pembuatan ringkasan meta dibatalkan.",
    META_PROVIDER_ERROR:
      "Penyedia AI tidak dapat menyelesaikan permintaan. Periksa Pengaturan lalu coba lagi.",
  },
};

export const DICTIONARIES: Record<UiLanguage, UiDictionary> = { en: EN, id: ID };

export const STAGE_LABELS = {
  en: EN.stageLabels,
  id: ID.stageLabels,
} as Record<UiLanguage, Record<string, string>>;

export const BRIDGE_ERROR_CODES = {
  en: EN.bridgeErrors,
  id: ID.bridgeErrors,
} as Record<UiLanguage, Record<string, string>>;

export type BridgeErrorResult = {
  error?: string | null;
  error_code?: string | null;
};

function lookup(dict: unknown, dotKey: string): string | undefined {
  let current: unknown = dict;
  for (const part of dotKey.split(".")) {
    if (!current || typeof current !== "object") return undefined;
    current = (current as Record<string, unknown>)[part];
  }
  return typeof current === "string" ? current : undefined;
}

export function interpolate(
  template: string,
  vars?: Record<string, string | number | null | undefined>,
): string {
  if (!vars) return template;
  return template.replace(/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/g, (match, name: string) => {
    const value = vars[name];
    return value === null || value === undefined ? match : String(value);
  });
}

/**
 * Translate a dot-key (e.g. `"rail.library"`) for `lang` (default EN),
 * interpolating `{{var}}` placeholders. Unknown keys return the key itself.
 */
export function t(
  key: string,
  lang?: UiLanguage | string | null,
  vars?: Record<string, string | number | null | undefined>,
): string {
  const resolved = lookup(DICTIONARIES[normalizeUiLanguage(lang)], key) ?? key;
  return interpolate(resolved, vars);
}

/** Localized label for a backend job stage; unknown stages pass through. */
export function formatStageLabel(
  stage: string | null | undefined,
  lang?: UiLanguage | string | null,
): string {
  const raw = String(stage ?? "");
  if (!raw) return raw;
  return STAGE_LABELS[normalizeUiLanguage(lang)][raw] ?? raw;
}

/**
 * User-facing message for a bridge envelope: the localized `error_code`
 * wins, then the backend English `error`, then the local `fallback`.
 */
export function formatBridgeError(
  result: BridgeErrorResult | null | undefined,
  lang?: UiLanguage | string | null,
  fallback?: string | null,
): string {
  const language = normalizeUiLanguage(lang);
  const code = result?.error_code?.trim();
  if (code && BRIDGE_ERROR_CODES[language][code]) {
    return BRIDGE_ERROR_CODES[language][code];
  }
  const backendError = result?.error?.trim();
  if (backendError) return backendError;
  const localFallback = fallback?.trim();
  if (localFallback) return localFallback;
  return lookup(DICTIONARIES[language], "common.somethingWentWrong") ?? "";
}
