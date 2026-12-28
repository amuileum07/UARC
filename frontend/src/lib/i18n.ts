import { useSyncExternalStore } from "react";
import { en } from "../locales/en.ts";
import enBackend from "../locales/en.backend.json" with { type: "json" };

/** Korean is the source text; other languages map from it. */
const catalogs: Record<string, Record<string, string>> = { ko: {}, en };
export const languageNames = { ko: "한국어", en: "English" } as const;
export type Language = keyof typeof languageNames;

const STORAGE_KEY = "uarc-language";
const listeners = new Set<() => void>();
let language: Language = stored();

function stored(): Language {
  try {
    const value = globalThis.localStorage?.getItem(STORAGE_KEY);
    return value && Object.hasOwn(languageNames, value)
      ? (value as Language)
      : "ko";
  } catch {
    return "ko";
  }
}

export const currentLanguage = () => language;

export function setLanguage(next: Language) {
  language = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    // The choice still applies until the window closes.
  }
  for (const listener of listeners) listener();
}

/** Re-render the caller, and so its children, when the language changes. */
export function useLanguage(): Language {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }, currentLanguage);
}

type Value = string | number | boolean | null | undefined;

/** Translate Korean source text and fill its `{0}`, `{1}` placeholders.
 * Text without a translation stays readable in Korean. */
export function t(source: string, ...values: Value[]): string {
  const text = catalogs[language][source] ?? source;
  if (!values.length) return text;
  return text.replace(/\{(\d+)\}/g, (_, index) => {
    const value = values[Number(index)];
    return value == null || typeof value === "boolean" ? "" : String(value);
  });
}

/** Messages arrive with their values filled in, so `{0}` becomes a capture. */
const messagePatterns = Object.entries(enBackend)
  .filter(([source]) => source.length >= 8)
  .sort(([a], [b]) => b.length - a.length)
  .map(([source, english]) => {
    const escaped = source.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
    const pattern = escaped
      .replace(/\{\d+\}$/, "([\\s\\S]+)")
      .replace(/\{\d+\}/g, "([\\s\\S]+?)");
    return [new RegExp(pattern), english] as const;
  });

/** Translate a finished Korean message from the Python engine.
 * Its values may be messages too; unknown text stays as received. */
export function translateMessage(message: string): string {
  if (language === "ko" || !/[가-힣]/.test(message)) return message;
  const exact = (enBackend as Record<string, string>)[message];
  if (exact !== undefined) return exact;
  for (const [pattern, english] of messagePatterns) {
    const match = pattern.exec(message);
    if (!match) continue;
    const before = message.slice(0, match.index);
    const after = message.slice(match.index + match[0].length);
    const text = english.replace(/\{(\d+)\}/g, (_, index) =>
      translateMessage(match[Number(index) + 1]),
    );
    return translateMessage(before) + text + translateMessage(after);
  }
  return message;
}
