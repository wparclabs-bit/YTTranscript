import type {
  SttProvider,
  WhisperModelItem,
  WhisperStatusPayload,
  WhisperVariant,
} from "../lib/types";

/**
 * Pure helpers for the local whisper.cpp panel (Phase B Slice B1, ADR 0012).
 * Catalog sizes match the pinned backend catalog in
 * ``src/whisper_local.py`` byte-for-byte; display labels stay approximate
 * (``~21 MB``) because they describe the download a user is about to start.
 */

export type WhisperVariantInfo = {
  id: WhisperVariant;
  label: string;
  sizeLabel: string;
  bytes: number;
  blurb: string;
  /** Explicit size/driver warning for large GPU downloads; null for CPU. */
  warning: string | null;
};

export const WHISPER_VARIANTS: WhisperVariantInfo[] = [
  {
    id: "blas",
    label: "OpenBLAS CPU",
    sizeLabel: "~21 MB",
    bytes: 21955392,
    blurb: "Recommended CPU runtime — fast matrix math, no GPU needed.",
    warning: null,
  },
  {
    id: "cpu",
    label: "Standard CPU",
    sizeLabel: "~9 MB",
    bytes: 9168428,
    blurb: "Smallest download; plain CPU inference.",
    warning: null,
  },
  {
    id: "cuda12",
    label: "NVIDIA CUDA 12.4",
    sizeLabel: "~702 MB",
    bytes: 735571214,
    blurb: "GPU-accelerated; requires an NVIDIA driver with CUDA 12.4+.",
    warning: "Large download (~702 MB). Only install with a CUDA 12.4+ NVIDIA driver.",
  },
  {
    id: "cuda11",
    label: "NVIDIA CUDA 11.8",
    sizeLabel: "~731 MB",
    bytes: 766166703,
    blurb: "GPU-accelerated for older NVIDIA drivers.",
    warning: "Large download (~731 MB). Only install with a CUDA 11.8+ NVIDIA driver.",
  },
];

export type WhisperModelCatalogEntry = {
  id: string;
  file: string;
  sizeBytes: number;
  blurb: string;
};

export const WHISPER_MODEL_CATALOG: WhisperModelCatalogEntry[] = [
  { id: "tiny", file: "ggml-tiny.bin", sizeBytes: 77691713, blurb: "Fastest — rough drafts, lowest accuracy." },
  { id: "base", file: "ggml-base.bin", sizeBytes: 147951465, blurb: "Fast — decent with clear speech." },
  { id: "small", file: "ggml-small.bin", sizeBytes: 487601967, blurb: "Balanced speed and accuracy — recommended default." },
  { id: "large-v3-turbo-q5_0", file: "ggml-large-v3-turbo-q5_0.bin", sizeBytes: 574041195, blurb: "Accurate large-v3 turbo (quantized) — slower." },
  { id: "medium", file: "ggml-medium.bin", sizeBytes: 1533763059, blurb: "Most accurate — full size, slowest." },
];

export const DEFAULT_WHISPER_MODEL_FILE = "ggml-small.bin";

const MODEL_IDS = new Set(WHISPER_MODEL_CATALOG.map((entry) => entry.id));

/** Human-readable byte size for model rows (``78 MB``, ``1.5 GB``). */
export function formatWhisperSize(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return "—";
  if (bytes >= 1_000_000_000) return `${(bytes / 1_000_000_000).toFixed(1)} GB`;
  if (bytes >= 1_000_000) return `${Math.round(bytes / 1_000_000)} MB`;
  if (bytes >= 1_000) return `${Math.round(bytes / 1_000)} KB`;
  return `${bytes} B`;
}

export function whisperVariantInfo(variant: string): WhisperVariantInfo {
  return WHISPER_VARIANTS.find((entry) => entry.id === variant) ?? WHISPER_VARIANTS[1];
}

export function isCudaVariant(variant: string): boolean {
  return variant === "cuda12" || variant === "cuda11";
}

/** Explicit warning shown before a large CUDA download starts; null otherwise. */
export function whisperVariantWarning(variant: string): string | null {
  return whisperVariantInfo(variant).warning;
}

/** Canonical ``ggml-<id>.bin`` for a catalog id or filename; null otherwise. */
export function modelFileForId(value: string | null | undefined): string | null {
  const text = String(value ?? "").trim().toLowerCase();
  if (MODEL_IDS.has(text)) return `ggml-${text}.bin`;
  if (text.startsWith("ggml-") && text.endsWith(".bin")) {
    const id = text.slice("ggml-".length, -".bin".length);
    if (MODEL_IDS.has(id)) return text;
  }
  return null;
}

export function isWhisperModelValue(value: string | null | undefined): boolean {
  return modelFileForId(value) !== null;
}

/**
 * Provider-switch model isolation (ADR 0012 §3): switching to the local
 * provider snaps any cloud leftover to a valid GGML filename; switching away
 * resets a GGML value to ``""`` (the cloud provider default).
 */
export function normalizeSttModelForProvider(
  provider: SttProvider,
  currentModel: string,
): string {
  if (provider === "whisper_local") {
    return modelFileForId(currentModel) ?? DEFAULT_WHISPER_MODEL_FILE;
  }
  return isWhisperModelValue(currentModel) ? "" : currentModel;
}

export type WhisperReadinessItem = {
  key: "binary" | "model" | "ffmpeg";
  label: string;
  ok: boolean;
  /** Actionable reason when not ok; empty when ready. */
  reason: string;
};

/**
 * Three-item readiness checklist with a specific fix for each missing part.
 *
 * ``selectedModel`` is the model currently picked in the settings draft
 * (before Save): when supplied it wins over the backend's saved
 * ``active_model``, so switching the radio from ``small`` (missing) to
 * ``tiny`` (downloaded) updates the checklist immediately without saving.
 */
export function readinessItems(
  status: WhisperStatusPayload | null | undefined,
  ffmpegAvailable: boolean,
  selectedModel?: string | null,
): WhisperReadinessItem[] {
  const binaryOk = Boolean(status?.binary?.available ?? status?.readiness?.binary);
  const draftModel = selectedModel ? modelFileForId(selectedModel) : null;
  const activeModel = draftModel ?? status?.active_model ?? DEFAULT_WHISPER_MODEL_FILE;
  const modelOk = status
    ? status.models.some((model) => model.file === activeModel && model.downloaded)
      || (activeModel === status.active_model && Boolean(status.readiness?.model))
    : false;
  return [
    {
      key: "binary",
      label: "Runtime",
      ok: binaryOk,
      reason: binaryOk ? "" : "Install whisper.cpp runtime first",
    },
    {
      key: "model",
      label: "Model",
      ok: modelOk,
      reason: modelOk ? "" : `Download selected model (${activeModel})`,
    },
    {
      key: "ffmpeg",
      label: "FFmpeg",
      ok: ffmpegAvailable,
      reason: ffmpegAvailable ? "" : "Install FFmpeg sidecar",
    },
  ];
}

/** First missing prerequisite reason, or null when everything is ready. */
export function firstMissingReason(items: WhisperReadinessItem[]): string | null {
  return items.find((item) => !item.ok)?.reason ?? null;
}

export function modelItemFor(
  status: WhisperStatusPayload | null | undefined,
  idOrFile: string,
): WhisperModelItem | null {
  if (!status) return null;
  return status.models.find((model) => model.id === idOrFile || model.file === idOrFile) ?? null;
}

export function activeModelItem(
  status: WhisperStatusPayload | null | undefined,
): WhisperModelItem | null {
  if (!status) return null;
  return status.models.find((model) => model.file === status.active_model) ?? null;
}

/**
 * Two-step delete guard: first click arms the row, second click deletes.
 * Toggling the armed row (or arming another row) moves/clears the arm.
 */
export function toggleDeleteArm(armedId: string | null, modelId: string): string | null {
  return armedId === modelId ? null : modelId;
}

export function deleteButtonLabel(armedId: string | null, modelId: string): string {
  return armedId === modelId ? "Confirm delete" : "Delete";
}

/** Busy guard: while a whisper job runs, no second install/delete may start. */
export function canStartWhisperAction(busyKey: string | null): boolean {
  return busyKey === null;
}

export function isWhisperActionBusy(busyKey: string | null): boolean {
  return busyKey !== null;
}
