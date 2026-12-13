/**
 * Radix Select cannot represent an option whose value is "" (it reads as
 * the unselected state), so the empty value is mapped transparently to a
 * sentinel inside the wrapper and converted back on change.
 */
export const EMPTY_SELECT_SENTINEL = "__yt_empty_option__";

export function toRadixValue(value: string): string {
  return value === "" ? EMPTY_SELECT_SENTINEL : value;
}

export function fromRadixValue(value: string): string {
  return value === EMPTY_SELECT_SENTINEL ? "" : value;
}

export type SelectOptionLike = { value: string; label?: string; disabled?: boolean };

/**
 * Effective Radix value for the trigger: the requested value when it matches
 * an option, otherwise the first enabled option — unless an explicit
 * placeholder owns the empty state, in which case "" (placeholder) is kept.
 * With no placeholder and no match the box therefore never renders blank.
 */
export function resolveSelectValue(
  value: string,
  options: SelectOptionLike[],
  placeholder?: string,
): string {
  const wanted = toRadixValue(value ?? "");
  if (options.some((option) => toRadixValue(option.value) === wanted)) {
    return wanted;
  }
  if (placeholder) return "";
  const first = options.find((option) => !option.disabled);
  return first ? toRadixValue(first.value) : "";
}
