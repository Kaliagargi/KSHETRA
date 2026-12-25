"use client";

import { DepthProfile } from "@/components/depth-profile";
import { ExperimentalLabel } from "@/components/notices";
import { UrgencyBadge } from "@/components/urgency-badge";
import type { Prediction } from "@/lib/api";
import { formatDay, formatMoment, indiaDay, reasonText, windowText } from "@/lib/format";
import { useText } from "@/lib/i18n";

/** The label and the days, first and largest: it is what a farmer opens the page for. */
export function Verdict({ result }: { result: Prediction }) {
  const { t, language } = useText();
  const today = indiaDay();
  const { first_day: first, last_day: last } = result;
  return (
    <section className={`verdict verdict-${result.label}`}>
      <ExperimentalLabel testData={result.test_data} />
      {result.old && <p className="notice notice-bad">{t("result.old")}</p>}
      <UrgencyBadge label={result.label} language={language} large />
      {first && last ? (
        <p className="window">
          {t("window.irrigate")} <strong>{windowText(first, last, today, language)}</strong>
        </p>
      ) : (
        <p className="window">
          {t(result.label === "not_sure" ? "window.not_sure" : "window.none")}
        </p>
      )}
      <h3>{t("result.why")}</h3>
      <ul>
        {result.reasons.map((reason) => (
          <li key={reason.code}>{reasonText(reason, language)}</li>
        ))}
      </ul>
      <p className="hint">{t("result.check_first")}</p>
    </section>
  );
}

export function PatchLegend({ result }: { result: Prediction }) {
  const { t } = useText();
  if (!result.patches.length) return <p className="hint">{t("patch.none")}</p>;
  const area = (label: string) =>
    result.patches
      .filter((p) => p.label === label)
      .reduce((sum, p) => sum + p.area_ha, 0)
      .toFixed(2);
  return (
    <div>
      <ul className="legend">
        {(["drier", "similar", "wetter"] as const).map((label) => (
          <li key={label}>
            <span className={`swatch swatch-${label}`} />
            {t(`patch.${label}`)} · {t("patch.area", { area: area(label) })}
          </li>
        ))}
      </ul>
      <p className="hint">{t("patch.caution")}</p>
    </div>
  );
}

export function Details({ result }: { result: Prediction }) {
  const { t, language } = useText();
  return (
    <section>
      <h2>{t("depth.title")}</h2>
      <DepthProfile depths={result.depths} />
      <p className="hint">
        {t("result.made", { time: formatMoment(result.created_at, language) })}{" "}
        {t("result.weather", { day: formatDay(result.weather_day, language) })}{" "}
        {result.image_day
          ? t("result.image", { day: formatDay(result.image_day, language) })
          : t("result.no_image")}
      </p>
    </section>
  );
}
