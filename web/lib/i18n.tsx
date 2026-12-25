"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { type Language, type MessageKey, translate, type Values } from "@/lib/messages";

type Translator = {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: MessageKey, values?: Values) => string;
};
const Context = createContext<Translator | null>(null);

export function LanguageProvider(props: { start: Language; children: React.ReactNode }) {
  const [language, set] = useState(props.start);
  const setLanguage = useCallback((next: Language) => {
    set(next);
    document.cookie = `lang=${next}; path=/; max-age=31536000; samesite=lax`;
    document.documentElement.lang = next;
  }, []);
  const value = useMemo<Translator>(
    () => ({ language, setLanguage, t: (key, values) => translate(language, key, values) }),
    [language, setLanguage],
  );
  return <Context.Provider value={value}>{props.children}</Context.Provider>;
}

export function useText(): Translator {
  const found = useContext(Context);
  if (!found) throw new Error("LanguageProvider is missing");
  return found;
}
