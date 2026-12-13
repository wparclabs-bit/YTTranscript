/** Pure helpers for Library rename/delete (Wave 2B). */

export type RenameValidation = {
  ok: boolean;
  title: string;
  reason: string | null;
};

const MAX_LIBRARY_TITLE_LENGTH = 200;

/** Mirror of the backend title rules: trimmed, non-empty, no path separators. */
export function validateRenameTitle(raw: string): RenameValidation {
  const title = String(raw ?? "").trim();
  if (!title) {
    return { ok: false, title, reason: "Title cannot be empty." };
  }
  if (/[/\\]/.test(title) || /[\u0000-\u001f\u007f]/.test(title)) {
    return {
      ok: false,
      title,
      reason: "Title cannot contain / or \\ or control characters.",
    };
  }
  if (title.length > MAX_LIBRARY_TITLE_LENGTH) {
    return {
      ok: false,
      title,
      reason: `Title is too long (max ${MAX_LIBRARY_TITLE_LENGTH} characters).`,
    };
  }
  return { ok: true, title, reason: null };
}

/**
 * Selection after a library refresh: a freshly renamed item (preferredId,
 * whose path-derived id may have changed) wins, then the still-present
 * current selection, then the first item, then nothing.
 */
export function resolveSelectionAfterLibraryChange(
  items: Array<{ id: string }>,
  currentId: string | null | undefined,
  preferredId?: string | null,
): string | null {
  if (preferredId && items.some((item) => item.id === preferredId)) {
    return preferredId;
  }
  if (currentId && items.some((item) => item.id === currentId)) {
    return currentId;
  }
  return items[0]?.id ?? null;
}
