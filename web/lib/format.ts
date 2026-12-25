import type { Prediction } from "@/lib/api";
import { type Language, type MessageKey, translate, type Values } from "@/lib/messages";

const LOCALE: Record<Language, string> = { en: "en-IN", hi: "hi-IN" };

/** A calendar day such as 2026-12-25, shown the same wherever the phone thinks it is. */
export function formatDay(day: string, language: Language): string {
  return new Intl.DateTimeFormat(LOCALE[language], {
    day: "numeric",
    month: "short",
    weekday: "short",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));
}

/** A moment, in India time. */
export function formatMoment(iso: string, language: Language): string {
  return new Intl.DateTimeFormat(LOCALE[language], {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }).format(new Date(iso));
}

/** Today in India as 2026-12-25, optionally some days earlier. */
export function indiaDay(daysAgo = 0, now = new Date()): string {
  const day = new Date(now.getTime() - daysAgo * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(day);
}

export function reasonText(reason: Prediction["reasons"][number], language: Language): string {
  return translate(language, `reason.${reason.code}` as MessageKey, reason.values as Values);
}

/** "today", one day, or a span. */
export function windowText(first: string, last: string, today: string, language: Language) {
  const show = (day: string) =>
    day === today ? translate(language, "day.today") : formatDay(day, language);
  if (last <= first) return show(first);
  return translate(language, "day.span", { first: show(first), last: show(last) });
}
