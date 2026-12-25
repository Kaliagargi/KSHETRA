"use client";

import Link from "next/link";
import { useState } from "react";
import { ErrorNote } from "@/components/notices";
import { UrgencyBadge } from "@/components/urgency-badge";
import { errorKey, type FieldRow, type Label } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { useText } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/use-api";

const ORDER: Record<string, number> = { urgent: 0, soon: 1, watch: 2, not_sure: 3, fine: 4 };
const PAGE = 50;

/** The most urgent fields come first. */
export function FieldList() {
  const { t, language } = useText();
  const { me } = useSession();
  const [page, setPage] = useState(0);
  const { data, error } = useApi<FieldRow[]>(`/fields?page=${page}`);
  const rows = data?.toSorted((a, b) => (ORDER[a.label ?? ""] ?? 5) - (ORDER[b.label ?? ""] ?? 5));
  const isCentre = me.role === "centre";
  return (
    <div className="stack">
      <h1>{t(isCentre ? "fields.shared" : "nav.fields")}</h1>
      {error !== undefined && <ErrorNote text={t(errorKey(error))} />}
      {!data && !error && <p className="quiet">{t("app.loading")}</p>}
      {rows?.length === 0 && (
        <p className="notice">{t(isCentre ? "fields.none_shared" : "fields.none")}</p>
      )}
      <ul className="cards">
        {rows?.map((field) => (
          <li key={field.id}>
            <Link href={`/fields/${field.id}`}>
              <span>
                <strong>{field.name}</strong>
                <span className="quiet">
                  {[field.crop_name, t("draw.area", { area: field.area_ha.toFixed(2) })]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </span>
              <span className="end">
                <UrgencyBadge label={field.label as Label | null} language={language} />
                {field.run_date && (
                  <span className="quiet">{formatDay(field.run_date, language)}</span>
                )}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {(page > 0 || data?.length === PAGE) && (
        <div className="row">
          <button disabled={page === 0} onClick={() => setPage(page - 1)}>
            {t("fields.before")}
          </button>
          <button disabled={data?.length !== PAGE} onClick={() => setPage(page + 1)}>
            {t("fields.more")}
          </button>
        </div>
      )}
      {!isCentre && (
        <Link className="button main" href="/fields/new">
          {t("fields.add")}
        </Link>
      )}
    </div>
  );
}
