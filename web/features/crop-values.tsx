"use client";

import { useState } from "react";
import { ErrorNote } from "@/components/notices";
import { apiFetch, type CropDetail, type CropRow, errorKey } from "@/lib/api";
import { useText } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { useSession } from "@/lib/session";
import STATES from "@/lib/states.json";
import { useAction, useApi } from "@/lib/use-api";

/** Crops and their numbers. A crop gives irrigation advice only after an admin approves it. */
export function CropList() {
  const { t } = useText();
  const { data, error, reload } = useApi<CropRow[]>("/crops/all");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section>
      <h2>{t("crops.title")}</h2>
      <p className="hint">{t("crops.help")}</p>
      {error !== undefined && <ErrorNote text={t(errorKey(error))} />}
      <ul className="list">
        {data?.map((crop) => (
          <li key={crop.id} className="tall">
            <button
              type="button"
              className="plain"
              aria-expanded={open === crop.id}
              onClick={() => setOpen(open === crop.id ? null : crop.id)}
            >
              <strong>{crop.name}</strong>
              <span>{t(crop.approved_version ? "crops.approved" : "crops.not_approved")}</span>
            </button>
            {open === crop.id && <CropEditor id={crop.id} onChanged={reload} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

function CropEditor({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { t } = useText();
  const { me } = useSession();
  const { data, reload } = useApi<CropDetail>(`/crops/${id}/sources`);
  const approve = useAction();
  const search = useAction();
  if (!data) return <p className="quiet">{t("app.loading")}</p>;
  const changed = () => {
    void reload();
    onChanged();
  };
  const missing = data.needed.filter((key) => !data.values.some((v) => v.key === key));
  const isApproved = data.approved_version === data.latest_version;
  return (
    <div className="stack">
      <ValuesForm key={data.latest_version} crop={data} onSaved={changed} />
      {me.role === "admin" && data.latest_version !== null && !isApproved && (
        <div>
          <p className="hint">
            {missing.length
              ? t("crops.missing", {
                  names: missing.map((k) => t(`value.${k}` as MessageKey)).join(", "),
                })
              : t("crops.approve_hint")}
          </p>
          <button
            disabled={approve.busy || missing.length > 0}
            onClick={async () => {
              const body = { version: data.latest_version };
              const path = `/admin/crops/${id}/approve`;
              if (await approve.run(() => apiFetch(path, { method: "POST", body }))) changed();
            }}
          >
            {t("crops.approve", { version: data.latest_version })}
          </button>
          {approve.error !== null && <ErrorNote text={t(errorKey(approve.error))} />}
        </div>
      )}
      <Periods crop={data} onSaved={reload} />
      <h3>{t("crops.pages")}</h3>
      <p className="hint">{t("crops.pages_hint")}</p>
      {data.sources.length === 0 && <p className="quiet">{t("crops.no_pages")}</p>}
      {data.sources.map((page) => (
        <details key={page.url}>
          <summary>{page.title}</summary>
          <p>{page.text}</p>
          <a href={page.url} target="_blank" rel="noreferrer noopener">
            {page.url}
          </a>
        </details>
      ))}
      <button
        disabled={search.busy}
        onClick={() => search.run(() => apiFetch(`/crops/${id}/lookup`, { method: "POST" }))}
      >
        {t("crops.search_again")}
      </button>
    </div>
  );
}

function ValuesForm({ crop, onSaved }: { crop: CropDetail; onSaved: () => void }) {
  const { t } = useText();
  const { busy, error, run } = useAction();
  const start = Object.fromEntries(
    crop.values.map((v) => [v.key, { number: String(v.number), url: v.source_url }]),
  );
  const [rows, setRows] = useState<Record<string, { number: string; url: string }>>(start);
  const set = (key: string, change: Partial<{ number: string; url: string }>) =>
    setRows((old) => ({ ...old, [key]: { ...(old[key] ?? { number: "", url: "" }), ...change } }));
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    const values = crop.needed
      .filter((key) => rows[key]?.number)
      .map((key) => ({ key, number: Number(rows[key]!.number), source_url: rows[key]!.url }));
    const options = { method: "PUT", body: { values } };
    if (await run(() => apiFetch(`/crops/${crop.id}/values`, options))) onSaved();
  };
  return (
    <form onSubmit={save} className="values">
      {crop.needed.map((key) => {
        const name = t(`value.${key}` as MessageKey);
        return (
          <div key={key} className="value-row">
            <label htmlFor={`${crop.id}-${key}`}>{name}</label>
            <input
              id={`${crop.id}-${key}`}
              type="number"
              step="any"
              value={rows[key]?.number ?? ""}
              onChange={(event) => set(key, { number: event.target.value })}
            />
            <input
              type="url"
              aria-label={t("crops.source_of", { name })}
              placeholder={t("crops.source")}
              required={Boolean(rows[key]?.number)}
              value={rows[key]?.url ?? ""}
              onChange={(event) => set(key, { url: event.target.value })}
            />
          </div>
        );
      })}
      <button disabled={busy}>{t("crops.propose")}</button>
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
    </form>
  );
}

function Periods({ crop, onSaved }: { crop: CropDetail; onSaved: () => void }) {
  const { t } = useText();
  const { me } = useSession();
  const { busy, error, run } = useAction();
  const [state, setState] = useState("");
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [url, setUrl] = useState("");
  const pair = (day: string) => day.split("-").map(Number).slice(1);
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    const body = { state, first: pair(first), last: pair(last), source_url: url };
    const path = `/crops/${crop.id}/sowing-period`;
    if (await run(() => apiFetch(path, { method: "PUT", body }))) onSaved();
  };
  const show = ([month, day]: number[]) => `${day}/${month}`;
  return (
    <details>
      <summary>{t("period.title")}</summary>
      <p className="hint">{t("period.help")}</p>
      <ul className="list">
        {crop.periods.map((p) => (
          <li key={p.state}>
            <span>
              {p.state}: {show(p.first)} – {show(p.last)}
            </span>
            {p.approved ? (
              <span>{t("crops.approved")}</span>
            ) : me.role === "admin" ? (
              <button
                disabled={busy}
                onClick={async () => {
                  const options = { method: "POST", body: { state: p.state } };
                  const path = `/admin/crops/${crop.id}/approve-period`;
                  if (await run(() => apiFetch(path, options))) onSaved();
                }}
              >
                {t("period.approve")}
              </button>
            ) : (
              <span>{t("crops.not_approved")}</span>
            )}
          </li>
        ))}
      </ul>
      <form className="stack" onSubmit={save}>
        <select
          aria-label={t("field.state")}
          required
          value={state}
          onChange={(event) => setState(event.target.value)}
        >
          <option value="">{t("field.state")}</option>
          {STATES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <div className="row">
          <label>
            {t("period.first")}
            <input
              type="date"
              required
              value={first}
              onChange={(event) => setFirst(event.target.value)}
            />
          </label>
          <label>
            {t("period.last")}
            <input
              type="date"
              required
              value={last}
              onChange={(event) => setLast(event.target.value)}
            />
          </label>
        </div>
        <input
          type="url"
          required
          aria-label={t("crops.source")}
          placeholder={t("crops.source")}
          value={url}
          onChange={(event) => setUrl(event.target.value)}
        />
        <button disabled={busy}>{t("crops.propose")}</button>
        {error !== null && <ErrorNote text={t(errorKey(error))} />}
      </form>
    </details>
  );
}
