import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { getBridge } from "./bridge";
import {
  formatBridgeError,
  formatStageLabel,
  normalizeUiLanguage,
  t as translate,
  type BridgeErrorResult,
  type UiLanguage,
} from "./i18n";
import { resolveAuditLanguage } from "./auditParams.ts";

export const UI_LANGUAGE_STORAGE_KEY = "yttranscript.ui_language";

function readStoredLanguage(): UiLanguage {
  try {
    return normalizeUiLanguage(window.localStorage.getItem(UI_LANGUAGE_STORAGE_KEY));
  } catch {
    return "en";
  }
}

/**
 * Dev-only `?lang=` audit override: honored only with the mock bridge so
 * production behavior is unchanged, and never persisted to storage.
 */
function readInitialLanguage(): { lang: UiLanguage; fromUrl: boolean } {
  const stored = readStoredLanguage();
  if (getBridge().mode !== "mock") return { lang: stored, fromUrl: false };
  try {
    return resolveAuditLanguage(window.location.search, stored);
  } catch {
    return { lang: stored, fromUrl: false };
  }
}

function storeLanguage(lang: UiLanguage): void {
  try {
    window.localStorage.setItem(UI_LANGUAGE_STORAGE_KEY, lang);
  } catch {
    // Storage is only an optimistic, non-sensitive first-paint hint.
  }
}

export type I18nContextValue = {
  lang: UiLanguage;
  /**
   * Persist a new UI language via the bridge; rolls back on failure and
   * throws the bridge error result so callers can toast it localized.
   */
  setLang: (nextLang: UiLanguage | string) => Promise<UiLanguage>;
  /** Adopt the backend config language without a bridge write (on load). */
  syncFromConfig: (value: unknown) => void;
  t: (key: string, vars?: Record<string, string | number | null | undefined>) => string;
  formatStage: (stage: string | null | undefined) => string;
  formatError: (
    result: BridgeErrorResult | null | undefined,
    fallback?: string | null,
  ) => string;
};

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [initial] = useState(readInitialLanguage);
  const [lang, setLangState] = useState<UiLanguage>(initial.lang);
  const urlOverride = initial.fromUrl;
  const langRef = useRef(lang);
  langRef.current = lang;

  const apply = useCallback((next: UiLanguage) => {
    langRef.current = next;
    setLangState(next);
    storeLanguage(next);
  }, []);

  const syncFromConfig = useCallback(
    (value: unknown) => {
      // A `?lang=` audit override is display-only while mock mode is active.
      if (urlOverride) return;
      apply(normalizeUiLanguage(value));
    },
    [apply, urlOverride],
  );

  const setLang = useCallback(
    async (nextLang: UiLanguage | string): Promise<UiLanguage> => {
      const next = normalizeUiLanguage(nextLang);
      const previous = langRef.current;
      if (next === previous) return next;
      apply(next);
      try {
        const bridge = getBridge();
        const result = await bridge.setUiLanguage(next);
        if (!result.ok) {
          apply(previous);
          throw result;
        }
        const persisted = normalizeUiLanguage(
          result.data?.ui_language ?? result.ui_language ?? next,
        );
        if (persisted !== next) apply(persisted);
        return persisted;
      } catch (error) {
        if (langRef.current === next) apply(previous);
        throw error;
      }
    },
    [apply],
  );

  const value = useMemo<I18nContextValue>(
    () => ({
      lang,
      setLang,
      syncFromConfig,
      t: (key, vars) => translate(key, lang, vars),
      formatStage: (stage) => formatStageLabel(stage, lang),
      formatError: (result, fallback) => formatBridgeError(result, lang, fallback),
    }),
    [lang, setLang, syncFromConfig],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const context = useContext(I18nContext);
  if (!context) {
    // Wave 1 surfaces are always mounted under I18nProvider (see main.tsx);
    // a missing provider is a programming error, surfaced loudly in dev.
    throw new Error("useI18n must be used within I18nProvider");
  }
  return context;
}
