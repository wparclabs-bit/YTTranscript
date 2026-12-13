/**
 * Meta-Summary strings adapter (v1.12.0 Wave 1).
 *
 * The single source of truth now lives in `./i18n.ts` (`DICTIONARIES.meta` +
 * `bridgeErrors`); this module is a thin compatibility layer that rebuilds
 * the historical `MetaSummaryStrings` shape (including its function fields)
 * so existing callers (MetaSummaryModal, DocumentStudio provenance) keep
 * working unchanged in Wave 1.
 */
import { DICTIONARIES, normalizeUiLanguage, t, type UiLanguage } from "./i18n.ts";
import type { MetaSummaryModeId } from "./types";

export type SupportedUiLocale = UiLanguage;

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
  wordsWord: string;
  charsWord: string;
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

function build(locale: UiLanguage): MetaSummaryStrings {
  const dict = DICTIONARIES[locale];
  const meta = dict.meta;
  const errors: Record<string, string> = {};
  for (const [code, message] of Object.entries(dict.bridgeErrors)) {
    if (code.startsWith("META_")) errors[code] = message;
  }
  return {
    locale,
    title: meta.title,
    subtitle: meta.subtitle,
    modes: {
      master_guide: meta.modes.master_guide,
      comparison_matrix: meta.modes.comparison_matrix,
      actionable_playbook: meta.modes.actionable_playbook,
      consensus_debate: meta.modes.consensus_debate,
      study_qa: meta.modes.study_qa,
    },
    warnings: meta.warnings,
    strategyDirect: meta.strategyDirect,
    strategyMapReduce: meta.strategyMapReduce,
    uncheckFlagged: meta.uncheckFlagged,
    uncheckFlaggedCount: (count) => t("meta.uncheckFlaggedCount", locale, { count }),
    flaggedCalloutTitle: meta.flaggedCalloutTitle,
    flaggedCalloutHint: meta.flaggedCalloutHint,
    focusTopicHint: meta.focusTopicHint,
    advancedOptions: meta.advancedOptions,
    sourcesWord: meta.sourcesWord,
    tokensWord: meta.tokensWord,
    wordsWord: meta.wordsWord,
    charsWord: meta.charsWord,
    outputLanguageId: meta.outputLanguageId,
    outputLanguageEn: meta.outputLanguageEn,
    generate: meta.generate,
    cancel: meta.cancel,
    synthesize: meta.synthesize,
    select: meta.select,
    clear: meta.clear,
    close: meta.close,
    metaSummaryCount: (count) => t("meta.metaSummaryCount", locale, { count }),
    selectedCount: (count, max) => t("meta.selectedCount", locale, { count, max }),
    stageLabels: { ...meta.stageLabels },
    errors,
    genericError: meta.genericError,
    provenanceTitle: meta.provenanceTitle,
    synthesizedFrom: (count) => t("meta.synthesizedFrom", locale, { count }),
    modeLabel: meta.modeLabel,
    focusTopic: meta.focusTopic,
    focusTopicPlaceholder: meta.focusTopicPlaceholder,
    customInstructions: meta.customInstructions,
    customInstructionsPlaceholder: meta.customInstructionsPlaceholder,
    titleOptional: meta.titleOptional,
    outputLanguage: meta.outputLanguage,
    outputLanguageAuto: meta.outputLanguageAuto,
    strategy: meta.strategy,
    sourceCount: meta.sourceCount,
    sourcesTitle: meta.sourcesTitle,
    preflightTitle: meta.preflightTitle,
    checkingSources: meta.checkingSources,
    generating: meta.generating,
    doneMessage: meta.doneMessage,
    cancelledMessage: meta.cancelledMessage,
    metaBadge: meta.metaBadge,
    metaDisabledHint: meta.metaDisabledHint,
  };
}

const STRINGS: Record<SupportedUiLocale, MetaSummaryStrings> = {
  en: build("en"),
  id: build("id"),
};

export function getMetaSummaryStrings(locale?: SupportedUiLocale | string | null): MetaSummaryStrings {
  return STRINGS[normalizeUiLanguage(locale)];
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
