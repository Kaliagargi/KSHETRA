import en from "@/messages/en.json";
import hi from "@/messages/hi.json";

export type Language = "en" | "hi";
export type MessageKey = keyof typeof en;
export type Values = Record<string, string | number>;

// A key missing from the Hindi file is a type error here, so the build fails.
const MESSAGES: Record<Language, Record<MessageKey, string>> = { en, hi };

export function translate(language: Language, key: MessageKey, values: Values = {}): string {
  const text = MESSAGES[language][key] ?? MESSAGES[language]["error.error"];
  return text.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ""));
}
