"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { FieldMap } from "@/components/field-map";
import { ErrorNote } from "@/components/notices";
import { FieldTools } from "@/features/field-tools";
import { Details, PatchLegend, Verdict } from "@/features/result";
import { SowingCheck } from "@/features/sowing-check";
import { ApiError, apiFetch, errorKey, type Field, newKey, type Prediction } from "@/lib/api";
import { toCorners } from "@/lib/geo";
import { useText } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { readLastResult, saveLastResult } from "@/lib/saved";
import { useSession } from "@/lib/session";
import { useAction, useApi, useJob } from "@/lib/use-api";

const STEPS = ["weather", "images", "estimate"] as const;

export function FieldPage({ id, checkNow }: { id: string; checkNow: boolean }) {
  const { t } = useText();
  const { me } = useSession();
  const router = useRouter();
  const field = useApi<Field>(`/fields/${id}`);
  const latest = useApi<Prediction>(`/fields/${id}/predictions/latest`);
  const request = useAction();
  const [asked, setAsked] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [saved, setSaved] = useState<Prediction | null>(null);

  const jobId = asked ?? field.data?.active_job?.id ?? null;
  const { reload: reloadField } = field;
  const { reload: reloadResult } = latest;
  const job = useJob(jobId, (ended) => {
    setAsked(null);
    setFailed(ended.status === "failed" ? (ended.error_code ?? "error") : null);
    void reloadField();
    void reloadResult();
  });

  const { run } = request;
  const check = useCallback(async () => {
    setFailed(null);
    const key = newKey();
    await run(async () => {
      const path = `/fields/${id}/predictions`;
      const made = await apiFetch<{ id: string }>(path, { method: "POST", key });
      setAsked(made.id);
    });
  }, [id, run]);

  const started = useRef(false);
  useEffect(() => {
    if (!checkNow || started.current) return;
    started.current = true;
    router.replace(`/fields/${id}`);
    void check();
  }, [checkNow, check, id, router]);

  // Keep the last result on the phone, and show it when there is no connection.
  useEffect(() => {
    if (latest.data) saveLastResult(id, latest.data);
    // eslint-disable-next-line react-hooks/set-state-in-effect
    else setSaved(readLastResult(id));
  }, [id, latest.data]);

  const offline = latest.error instanceof ApiError && latest.error.code === "offline";
  const result = latest.data ?? (offline ? saved : null);
  if (field.error && !field.data && !result) return <ErrorNote text={t(errorKey(field.error))} />;
  if (!field.data && !result) return <p className="quiet">{t("app.loading")}</p>;

  const mine = me.role !== "centre";
  const running = Boolean(jobId && (!job || job.status === "queued" || job.status === "running"));
  return (
    <div className="stack">
      <div className="heading">
        <h1>{field.data?.name ?? t("nav.fields")}</h1>
        {field.data && (
          <p className="quiet">
            {[field.data.season?.crop_name, t("draw.area", { area: field.data.area_ha.toFixed(2) })]
              .filter(Boolean)
              .join(" · ")}
          </p>
        )}
      </div>
      {offline && <p className="notice">{t("result.offline")}</p>}
      {field.data && mine && <SowingCheck field={field.data} onSaved={reloadField} />}
      {result && <Verdict result={result} />}
      {!result && !running && <p className="notice">{t("result.none")}</p>}
      {mine && field.data && (
        <div>
          {running ? (
            <Progress step={job?.step ?? null} />
          ) : (
            <button className="main" disabled={request.busy} onClick={check}>
              {t(result ? "result.again" : "result.first")}
            </button>
          )}
          {request.error !== null && <ErrorNote text={t(errorKey(request.error))} />}
          {failed && <ErrorNote text={t(`error.${failed}` as MessageKey)} />}
        </div>
      )}
      {field.data && (
        <section>
          <h2>{t("map.title")}</h2>
          <FieldMap corners={toCorners(field.data.boundary)} patches={result?.patches} />
          {result && <PatchLegend result={result} />}
        </section>
      )}
      {result && <Details result={result} />}
      {field.data && (
        <p>
          <Link className="button" href={`/fields/${id}/irrigations`}>
            {t("irrigation.title")}
          </Link>
        </p>
      )}
      {field.data && mine && <FieldTools field={field.data} onChanged={reloadField} />}
    </div>
  );
}

function Progress({ step }: { step: string | null }) {
  const { t } = useText();
  const at = STEPS.findIndex((s) => s === step);
  return (
    <div className="progress" role="status">
      <strong>{t("job.running")}</strong>
      <ol>
        {STEPS.map((name, i) => (
          <li key={name} data-state={i < at ? "done" : i === at ? "now" : "later"}>
            {t(`job.${name}`)}
          </li>
        ))}
      </ol>
      <p className="hint">{t("job.leave")}</p>
    </div>
  );
}
