"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { LanguageSwitch } from "@/components/language-switch";
import { ErrorNote } from "@/components/notices";
import { useText } from "@/lib/i18n";

export default function LoginPage() {
  return (
    <Suspense>
      <Login />
    </Suspense>
  );
}

function Login() {
  const { t } = useText();
  const query = useSearchParams();
  const next = encodeURIComponent(query.get("next") ?? "/fields");
  return (
    <main className="front">
      <LanguageSwitch />
      <h1>{t("app.name")}</h1>
      {query.has("failed") && <ErrorNote text={t("login.failed")} />}
      <p className="lead">{t("login.text")}</p>
      <a className="button main" href={`/api/v1/auth/login?next=${next}`}>
        {t("login.button")}
      </a>
      <p className="hint">{t("login.help")}</p>
    </main>
  );
}
