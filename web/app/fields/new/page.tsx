"use client";

import { NewFieldForm } from "@/features/new-field-form";
import { useText } from "@/lib/i18n";

export default function Page() {
  const { t } = useText();
  return (
    <div className="stack">
      <h1>{t("fields.add")}</h1>
      <NewFieldForm />
    </div>
  );
}
