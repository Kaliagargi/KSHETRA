"use client";

import { useText } from "@/lib/i18n";

export function WakingNotice() {
  const { t } = useText();
  return (
    <div className="notice" role="status">
      <strong>{t("waking.title")}</strong>
      <p>{t("waking.text")}</p>
    </div>
  );
}

export function ErrorNote({ text }: { text: string }) {
  return (
    <p className="notice notice-bad" role="alert">
      {text}
    </p>
  );
}

/** Shown with every result until a model has passed its checks on Indian fields. */
export function ExperimentalLabel({ testData }: { testData: boolean }) {
  const { t } = useText();
  return testData ? (
    <p className="notice notice-bad">
      <strong>{t("test.title")}</strong> {t("test.text")}
    </p>
  ) : (
    <p className="notice">
      <strong>{t("experimental.title")}</strong> {t("experimental.text")}
    </p>
  );
}
