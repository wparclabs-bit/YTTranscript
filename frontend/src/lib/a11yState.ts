/** Pure focus-trap index arithmetic for the Modal primitive. */

/** Next focusable index when Tab (or Shift+Tab) wraps inside a dialog. */
export function nextTrapIndex(current: number, count: number, shiftKey: boolean): number {
  if (!Number.isFinite(count) || count <= 0) return -1;
  const safe = Math.trunc(count);
  if (!Number.isFinite(current) || current < 0 || current >= safe) {
    return shiftKey ? safe - 1 : 0;
  }
  return shiftKey ? (current - 1 + safe) % safe : (current + 1) % safe;
}
