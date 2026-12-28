"use client";

import Link from "next/link";
import { LanguageSwitch } from "@/components/language-switch";
import { useText } from "@/lib/i18n";

export default function Home() {
  const { t } = useText();
  return (
    <main className="front">
      <LanguageSwitch />
      <h1>{t("app.name")}</h1>
      <p className="lead">{t("home.lead")}</p>
      <Link className="button main" href="/fields">
        {t("home.open")}
      </Link>
      <p><Link href="/chilli">{t("nav.chilli")} →</Link></p>
      <h2>{t("home.how")}</h2>
      <ol>
        <li>{t("home.step1")}</li>
        <li>{t("home.step2")}</li>
        <li>{t("home.step3")}</li>
      </ol>
      <p className="notice">{t("home.honest")}</p>
    </main>
  );
}
