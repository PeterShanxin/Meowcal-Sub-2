import { getLocale } from "./index";

const names = new Map<string, Intl.DisplayNames>();

export function displayName(
  tag: string,
  englishName: string,
  locale: string = getLocale(),
): string {
  let formatter = names.get(locale);
  if (!formatter) {
    formatter = new Intl.DisplayNames(locale, { type: "language", fallback: "none" });
    names.set(locale, formatter);
  }
  return formatter.of(tag) ?? englishName;
}
