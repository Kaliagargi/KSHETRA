"use client";

import { useText } from "@/lib/i18n";
import type { Language } from "@/lib/messages";

const NAMES: Record<Language, string> = { en: "English", hi: "हिन्दी" };

export function LanguageSwitch({ onChange }: { onChange?: (language: Language) => void }) {
  const { language, setLanguage, t } = useText();
  return (
    <div className="switch" role="group" aria-label={t("settings.language")}>
      {(Object.keys(NAMES) as Language[]).map((code) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={language === code}
          onClick={() => (onChange ?? setLanguage)(code)}
        >
          {NAMES[code]}
        </button>
      ))}
    </div>
  );
}
