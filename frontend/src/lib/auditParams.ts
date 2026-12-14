import type { LibraryItem, UiLanguage } from "./types";
import { normalizeUiLanguage } from "./i18n.ts";
import { canSelectForMeta, META_MIN_SELECTION } from "./metaSummaryState.ts";

/**
 * Dev-only audit URL parameters used by the User Guide screenshot capture.
 * They never change production behavior: `?lang=` only overrides the
 * displayed language while the mock bridge is active, and `?demo=meta`
 * only opens the Meta-Summary modal from mock fixtures.
 */

export function parseAuditLang(search: string): UiLanguage | null {
  const raw = new URLSearchParams(search).get("lang");
  if (!raw) return null;
  const lowered = raw.trim().toLowerCase();
  return lowered === "en" || lowered === "id" ? lowered : null;
}

/**
 * Resolve the first-paint language: a valid `?lang=` wins over the stored
 * hint, invalid values fall back to it. `fromUrl` tells callers whether the
 * value is display-only (never persisted).
 */
export function resolveAuditLanguage(
  search: string,
  stored: unknown,
): { lang: UiLanguage; fromUrl: boolean } {
  const override = parseAuditLang(search);
  if (override) return { lang: override, fromUrl: true };
  return { lang: normalizeUiLanguage(stored), fromUrl: false };
}

/** The first eligible mock sources used by `?demo=meta` (needs 2–10). */
export function getMetaDemoSourceIds(library: readonly LibraryItem[]): string[] {
  const ids = library.filter((item) => canSelectForMeta(item)).map((item) => item.id);
  return ids.length >= META_MIN_SELECTION ? ids.slice(0, META_MIN_SELECTION) : [];
}
