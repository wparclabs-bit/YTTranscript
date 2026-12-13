import type { MetaSummaryModeId } from "./types";

export type SupportedUiLocale = "en" | "id";

export const META_MODE_IDS: MetaSummaryModeId[] = [
  "master_guide",
  "comparison_matrix",
  "actionable_playbook",
  "consensus_debate",
  "study_qa",
];

export type MetaModeStrings = {
  label: string;
  description: string;
};

export type MetaSummaryStrings = {
  locale: SupportedUiLocale;
  title: string;
  subtitle: string;
  modes: Record<MetaSummaryModeId, MetaModeStrings>;
  warnings: {
    music: string;
    tooShort: string;
    duplicate: string;
    summaryOnly: string;
  };
  strategyDirect: string;
  strategyMapReduce: string;
  uncheckFlagged: string;
  uncheckFlaggedCount: (count: number) => string;
  flaggedCalloutTitle: string;
  flaggedCalloutHint: string;
  focusTopicHint: string;
  advancedOptions: string;
  sourcesWord: string;
  tokensWord: string;
  outputLanguageId: string;
  outputLanguageEn: string;
  generate: string;
  cancel: string;
  synthesize: string;
  select: string;
  clear: string;
  close: string;
  metaSummaryCount: (count: number) => string;
  selectedCount: (count: number, max: number) => string;
  stageLabels: Record<string, string>;
  errors: Record<string, string>;
  genericError: string;
  provenanceTitle: string;
  synthesizedFrom: (count: number) => string;
  modeLabel: string;
  focusTopic: string;
  focusTopicPlaceholder: string;
  customInstructions: string;
  customInstructionsPlaceholder: string;
  titleOptional: string;
  outputLanguage: string;
  outputLanguageAuto: string;
  strategy: string;
  sourceCount: string;
  sourcesTitle: string;
  preflightTitle: string;
  checkingSources: string;
  generating: string;
  doneMessage: string;
  cancelledMessage: string;
  metaBadge: string;
  metaDisabledHint: string;
};

const EN: MetaSummaryStrings = {
  locale: "en",
  title: "Meta-Summary Studio",
  subtitle:
    "Synthesize 2-10 sources into one cited document. Off-topic and music sources are triaged into Skipped & Outlier Sources, never forced into the synthesis.",
  modes: {
    master_guide: {
      label: "Master Guide",
      description: "Executive summary, thematic synthesis, and unique takeaways across all sources.",
    },
    comparison_matrix: {
      label: "Comparison Matrix",
      description: "Side-by-side criteria, pros/cons, best-for guidance, and a final verdict.",
    },
    actionable_playbook: {
      label: "Actionable Playbook / SOP",
      description: "Goal and prerequisites, ordered steps, common pitfalls, and a ready-to-use checklist.",
    },
    consensus_debate: {
      label: "Consensus vs. Debate",
      description: "Strong consensus, conflicts and version differences, and unverified claims.",
    },
    study_qa: {
      label: "Study / Q&A Pack",
      description: "Core concepts explained, a cross-source glossary, and practice Q&A with cited answers.",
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
  uncheckFlaggedCount: (count) => `Uncheck flagged (${count})`,
  flaggedCalloutTitle: "Some sources need review",
  flaggedCalloutHint:
    "Music, lyrics, and too-short sources are flagged. Uncheck them to keep only sources ready for synthesis.",
  focusTopicHint: "Helps exclude off-topic or music tracks automatically",
  advancedOptions: "Advanced options",
  sourcesWord: "sources",
  tokensWord: "tokens",
  outputLanguageId: "Bahasa Indonesia",
  outputLanguageEn: "English",
  generate: "Generate Meta-Summary",
  cancel: "Cancel",
  synthesize: "Synthesize…",
  select: "Select",
  clear: "Clear",
  close: "Close",
  metaSummaryCount: (count) => `Meta-Summary (${count})`,
  selectedCount: (count, max) => `${count} / ${max} selected`,
  stageLabels: {
    preparing: "Preparing",
    analyzing_source: "Analyzing source",
    synthesizing: "Synthesizing",
    finalizing: "Finalizing",
    done: "Done",
    cancelled: "Cancelled",
    error: "Error",
  },
  errors: {
    META_TOO_FEW_SOURCES: "Select at least 2 sources to synthesize.",
    META_TOO_MANY_SOURCES: "Select at most 10 sources to synthesize.",
    META_TOO_MANY_DUPLICATES: "Each source can only be selected once.",
    META_SOURCE_NOT_FOUND: "One of the selected sources could not be found in the library.",
    META_INVALID_SOURCE_TYPE: "A meta-summary cannot be used as a meta-summary source.",
    META_NO_USABLE_CONTENT: "None of the selected sources has usable content yet.",
    META_INVALID_MODE: "Pick a valid synthesis mode.",
    META_CANCELLED: "Meta-summary generation was cancelled.",
    META_PROVIDER_ERROR: "The AI provider could not complete the request. Check Settings and try again.",
  },
  genericError: "Something went wrong while preparing the meta-summary.",
  provenanceTitle: "Sources & provenance",
  synthesizedFrom: (count) => `Synthesized from ${count} sources`,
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
};

const ID: MetaSummaryStrings = {
  locale: "id",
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
      description: "Kriteria berdampingan, kelebihan/kekurangan, paling cocok untuk, dan kesimpulan akhir.",
    },
    actionable_playbook: {
      label: "Playbook Aksi / SOP",
      description: "Tujuan dan prasyarat, langkah terurut, kesalahan umum, dan checklist siap pakai.",
    },
    consensus_debate: {
      label: "Konsensus vs. Debat",
      description: "Konsensus kuat, konflik dan perbedaan versi, serta klaim yang belum terverifikasi.",
    },
    study_qa: {
      label: "Paket Belajar / T&J",
      description: "Konsep inti yang dijelaskan, glosarium lintas sumber, dan latihan T&J bersitasi.",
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
  uncheckFlaggedCount: (count) => `Batalkan yang ditandai (${count})`,
  flaggedCalloutTitle: "Beberapa sumber perlu diperiksa",
  flaggedCalloutHint:
    "Musik, lirik, dan sumber terlalu pendek ditandai. Batalkan centangnya agar hanya sumber yang siap disintesis yang tersisa.",
  focusTopicHint: "Membantu mengecualikan trek di luar topik atau musik secara otomatis",
  advancedOptions: "Opsi lanjutan",
  sourcesWord: "sumber",
  tokensWord: "token",
  outputLanguageId: "Bahasa Indonesia",
  outputLanguageEn: "English",
  generate: "Buat Ringkasan Meta",
  cancel: "Batal",
  synthesize: "Sintesiskan…",
  select: "Pilih",
  clear: "Bersihkan",
  close: "Tutup",
  metaSummaryCount: (count) => `Ringkasan Meta (${count})`,
  selectedCount: (count, max) => `${count} / ${max} dipilih`,
  stageLabels: {
    preparing: "Menyiapkan",
    analyzing_source: "Menganalisis sumber",
    synthesizing: "Menyintesis",
    finalizing: "Menyelesaikan",
    done: "Selesai",
    cancelled: "Dibatalkan",
    error: "Gagal",
  },
  errors: {
    META_TOO_FEW_SOURCES: "Pilih minimal 2 sumber untuk disintesis.",
    META_TOO_MANY_SOURCES: "Pilih maksimal 10 sumber untuk disintesis.",
    META_TOO_MANY_DUPLICATES: "Setiap sumber hanya boleh dipilih satu kali.",
    META_SOURCE_NOT_FOUND: "Salah satu sumber yang dipilih tidak ditemukan di pustaka.",
    META_INVALID_SOURCE_TYPE: "Ringkasan meta tidak dapat dipakai sebagai sumber ringkasan meta.",
    META_NO_USABLE_CONTENT: "Belum ada sumber terpilih yang memiliki isi yang dapat dipakai.",
    META_INVALID_MODE: "Pilih mode sintesis yang valid.",
    META_CANCELLED: "Pembuatan ringkasan meta dibatalkan.",
    META_PROVIDER_ERROR: "Penyedia AI tidak dapat menyelesaikan permintaan. Periksa Pengaturan lalu coba lagi.",
  },
  genericError: "Terjadi kesalahan saat menyiapkan ringkasan meta.",
  provenanceTitle: "Sumber & Provenans",
  synthesizedFrom: (count) => `Disintesis dari ${count} sumber`,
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
};

const STRINGS: Record<SupportedUiLocale, MetaSummaryStrings> = { en: EN, id: ID };

export function getMetaSummaryStrings(locale?: SupportedUiLocale | string | null): MetaSummaryStrings {
  if (locale === "id") return ID;
  return EN;
}

export function metaErrorMessage(
  strings: MetaSummaryStrings,
  code?: string | null,
  fallback?: string | null,
): string {
  if (code && strings.errors[code]) return strings.errors[code];
  return fallback?.trim() ? fallback : strings.genericError;
}

export function warningLabel(strings: MetaSummaryStrings, code: string): string {
  switch (code) {
    case "music_or_lyrics":
      return strings.warnings.music;
    case "empty_or_too_short":
      return strings.warnings.tooShort;
    case "possible_duplicate":
      return strings.warnings.duplicate;
    case "summary_only":
      return strings.warnings.summaryOnly;
    default:
      return code;
  }
}

export function strategyLabel(strings: MetaSummaryStrings, strategy: string): string {
  return strategy === "map_reduce" ? strings.strategyMapReduce : strings.strategyDirect;
}
