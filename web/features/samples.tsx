"use client";

import { useState } from "react";
import { ErrorNote } from "@/components/notices";
import { apiFetch, errorKey, type Evaluation, type FieldRow } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import { useText } from "@/lib/i18n";
import { useAction, useApi } from "@/lib/use-api";

const EMPTY = { lon: "", lat: "", top: "0", bottom: "10", taken: "", moisture: "", density: "" };

/** A soil sample measured by the centre, to be compared with what the app said before. */
export function SampleForm({ onSaved }: { onSaved: () => void }) {
  const { t } = useText();
  const { busy, error, run } = useAction();
  const { data: fields } = useApi<FieldRow[]>("/fields");
  const [fieldId, setFieldId] = useState("");
  const [values, setValues] = useState(EMPTY);
  const [byWeight, setByWeight] = useState(true);
  const [method, setMethod] = useState("");
  const [done, setDone] = useState(false);
  const input = (name: keyof typeof EMPTY, type: string, required = true) => (
    <input
      id={`sample-${name}`}
      type={type}
      step="any"
      required={required}
      value={values[name]}
      onChange={(event) => setValues({ ...values, [name]: event.target.value })}
    />
  );

  const locate = () =>
    navigator.geolocation?.getCurrentPosition(({ coords }) =>
      setValues((old) => ({
        ...old,
        lon: coords.longitude.toFixed(6),
        lat: coords.latitude.toFixed(6),
      })),
    );
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    const body = {
      field_id: fieldId,
      lon: Number(values.lon),
      lat: Number(values.lat),
      top_cm: Number(values.top),
      bottom_cm: Number(values.bottom),
      taken_at: new Date(values.taken).toISOString(),
      moisture_pct: Number(values.moisture),
      by_weight: byWeight,
      bulk_density: values.density ? Number(values.density) : null,
      method,
    };
    const saved = await run(() => apiFetch("/samples", { method: "POST", body }));
    setDone(saved);
    if (saved) {
      setValues({ ...values, moisture: "" });
      onSaved();
    }
  };
  return (
    <section>
      <h2>{t("sample.title")}</h2>
      <p className="hint">{t("sample.help")}</p>
      {fields?.length === 0 && <p className="notice">{t("sample.no_fields")}</p>}
      <form className="stack panel" onSubmit={save}>
        <div className="question">
          <label htmlFor="sample-field">{t("sample.field")}</label>
          <select
            id="sample-field"
            required
            value={fieldId}
            onChange={(event) => setFieldId(event.target.value)}
          >
            <option value="" />
            {fields?.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </div>
        <div className="row">
          <label htmlFor="sample-lat">
            {t("sample.lat")}
            {input("lat", "number")}
          </label>
          <label htmlFor="sample-lon">
            {t("sample.lon")}
            {input("lon", "number")}
          </label>
          <button type="button" onClick={locate}>
            {t("draw.find_me")}
          </button>
        </div>
        <div className="row">
          <label htmlFor="sample-top">
            {t("sample.top")}
            {input("top", "number")}
          </label>
          <label htmlFor="sample-bottom">
            {t("sample.bottom")}
            {input("bottom", "number")}
          </label>
        </div>
        <label htmlFor="sample-taken">
          {t("sample.taken")}
          {input("taken", "datetime-local")}
        </label>
        <div className="row">
          <label htmlFor="sample-moisture">
            {t("sample.moisture")}
            {input("moisture", "number")}
          </label>
          <label htmlFor="sample-kind">
            {t("sample.kind")}
            <select
              id="sample-kind"
              value={byWeight ? "weight" : "volume"}
              onChange={(event) => setByWeight(event.target.value === "weight")}
            >
              <option value="weight">{t("sample.by_weight")}</option>
              <option value="volume">{t("sample.by_volume")}</option>
            </select>
          </label>
          <label htmlFor="sample-density">
            {t("sample.density")}
            {input("density", "number", false)}
          </label>
        </div>
        <label htmlFor="sample-method">
          {t("sample.method")}
          <input
            id="sample-method"
            required
            minLength={2}
            maxLength={60}
            value={method}
            onChange={(event) => setMethod(event.target.value)}
          />
        </label>
        <button className="main" disabled={busy}>
          {t("app.save")}
        </button>
        {done && (
          <p className="notice" role="status">
            {t("sample.saved")}
          </p>
        )}
        {error !== null && <ErrorNote text={t(errorKey(error))} />}
      </form>
    </section>
  );
}

export function Comparison({ data }: { data: Evaluation | undefined }) {
  const { t, language } = useText();
  if (!data) return null;
  return (
    <section>
      <h2>{t("compare.title")}</h2>
      <p className="hint">{t("compare.help")}</p>
      {data.pairs.length === 0 && <p className="quiet">{t("compare.none")}</p>}
      <ul className="list">
        {data.depths.map((d) => (
          <li key={d.depth_cm}>
            <strong>{t("depth.cm", { depth: d.depth_cm })}</strong>
            <span>
              {d.agreement === null
                ? t("compare.too_few", { pairs: d.pairs, needed: data.min_pairs })
                : t("compare.agreement", { value: d.agreement, pairs: d.pairs })}
            </span>
          </li>
        ))}
      </ul>
      {data.pairs.length > 0 && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>{t("sample.field")}</th>
                <th>{t("sample.taken")}</th>
                <th>{t("depth.depth")}</th>
                <th>{t("depth.wetness")}</th>
                <th>{t("sample.moisture")}</th>
              </tr>
            </thead>
            <tbody>
              {data.pairs.map((p) => (
                <tr key={`${p.field_name}${p.taken_at}${p.depth_cm}${p.moisture_pct}`}>
                  <td>{p.field_name}</td>
                  <td>{formatMoment(p.taken_at, language)}</td>
                  <td>{t("depth.cm", { depth: p.depth_cm })}</td>
                  <td>
                    {Math.round(p.predicted)} ({Math.round(p.low)}–{Math.round(p.high)})
                  </td>
                  <td>
                    {p.moisture_pct}% {t(p.by_weight ? "sample.by_weight" : "sample.by_volume")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
