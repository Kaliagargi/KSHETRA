"use client";

import { CropList } from "@/features/crop-values";
import { Comparison, SampleForm } from "@/features/samples";
import type { Evaluation } from "@/lib/api";
import { useText } from "@/lib/i18n";
import { useRole, useSession } from "@/lib/session";
import { useApi } from "@/lib/use-api";

export default function Page() {
  const { t } = useText();
  const { me } = useSession();
  if (!useRole("centre", "admin")) return null;
  return (
    <div className="stack">
      <h1>{t("nav.centre")}</h1>
      <CropList />
      {me.role === "centre" && <Samples />}
    </div>
  );
}

function Samples() {
  const { data, reload } = useApi<Evaluation>("/evaluations");
  return (
    <>
      <SampleForm onSaved={reload} />
      <Comparison data={data} />
    </>
  );
}
