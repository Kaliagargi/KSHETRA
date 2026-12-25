"use client";

import { useState } from "react";
import { ErrorNote } from "@/components/notices";
import { type Sowing, SowingQuestion } from "@/features/sowing-question";
import { apiFetch, errorKey, type Field } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { useText } from "@/lib/i18n";
import { useAction } from "@/lib/use-api";

/** Asks about the sowing date when it is unknown, or was estimated and not yet confirmed. */
export function SowingCheck(props: { field: Field; onSaved: () => void }) {
  const { field } = props;
  const { t, language } = useText();
  const { busy, error, run } = useAction();
  const [changing, setChanging] = useState(false);
  const [sowing, setSowing] = useState<Sowing>(null);
  const season = field.season;
  if (!season || (season.sowing_source !== "unknown" && !field.ask_sowing)) return null;

  const save = async (value: Sowing) => {
    if (!value) return;
    const options = { method: "POST", body: value };
    if (await run(() => apiFetch(`/fields/${field.id}/sowing-date`, options))) props.onSaved();
  };
  const { sowing_earliest: first, sowing_latest: last } = season;
  return (
    <section className="notice stack">
      {first && last && !changing ? (
        <>
          <p>
            {t("sowing.estimate", {
              first: formatDay(first, language),
              last: formatDay(last, language),
            })}
          </p>
          <div className="row">
            <button disabled={busy} onClick={() => save({ earliest: first, latest: last })}>
              {t("sowing.right")}
            </button>
            <button onClick={() => setChanging(true)}>{t("sowing.wrong")}</button>
          </div>
        </>
      ) : (
        <>
          {!first && <p>{t("sowing.needed")}</p>}
          {field.usual_period && (
            <p className="hint">
              {t("sowing.usual", {
                first: formatDay(field.usual_period.earliest, language),
                last: formatDay(field.usual_period.latest, language),
              })}
            </p>
          )}
          <SowingQuestion onChange={setSowing} />
          <button disabled={busy || !sowing} onClick={() => save(sowing)}>
            {t("app.save")}
          </button>
        </>
      )}
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
    </section>
  );
}
