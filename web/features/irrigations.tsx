"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ErrorNote } from "@/components/notices";
import { apiFetch, errorKey, type Irrigation, newKey } from "@/lib/api";
import { formatDay, indiaDay } from "@/lib/format";
import { useText } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { useSession } from "@/lib/session";
import { useAction, useApi } from "@/lib/use-api";

const METHODS = ["flood", "furrow", "sprinkler", "drip", "other"] as const;

export function Irrigations({ fieldId }: { fieldId: string }) {
  const { t, language } = useText();
  const { me } = useSession();
  const { data, error, reload } = useApi<Irrigation[]>(`/fields/${fieldId}/irrigations`);
  return (
    <div className="stack">
      <h1>{t("irrigation.title")}</h1>
      <Link href={`/fields/${fieldId}`}>{t("irrigation.back")}</Link>
      {me.role !== "centre" && <IrrigationForm fieldId={fieldId} onSaved={reload} />}
      {error !== undefined && <ErrorNote text={t(errorKey(error))} />}
      {data?.length === 0 && <p className="quiet">{t("irrigation.none")}</p>}
      <ul className="list">
        {data?.map((item) => (
          <li key={item.id}>
            <strong>{formatDay(item.day, language)}</strong>
            <span>
              {item.amount_mm === null
                ? t("irrigation.unknown")
                : t("irrigation.mm", { mm: item.amount_mm })}
              {item.method && ` · ${t(`method.${item.method}` as MessageKey)}`}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function IrrigationForm(props: { fieldId: string; onSaved: () => void }) {
  const { t } = useText();
  const { busy, error, run } = useAction();
  const key = useRef("");
  const [day, setDay] = useState(indiaDay());
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("");
  const [done, setDone] = useState(false);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    key.current = newKey();
    const body = { day, amount_mm: amount ? Number(amount) : null, method: method || null };
    const options = { method: "POST", body, key: key.current };
    const saved = await run(() => apiFetch(`/fields/${props.fieldId}/irrigations`, options));
    setDone(saved);
    if (saved) {
      setAmount("");
      props.onSaved();
    }
  };
  return (
    <form className="stack panel" onSubmit={save}>
      <div className="question">
        <label htmlFor="day">{t("irrigation.day")}</label>
        <input
          id="day"
          type="date"
          required
          value={day}
          max={indiaDay()}
          min={indiaDay(364)}
          onChange={(event) => setDay(event.target.value)}
        />
      </div>
      <div className="question">
        <label htmlFor="amount">{t("irrigation.amount")}</label>
        <input
          id="amount"
          type="number"
          inputMode="decimal"
          min={1}
          max={300}
          step="any"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
        />
        <p className="hint">{t("irrigation.amount_hint")}</p>
      </div>
      <div className="question">
        <label htmlFor="method">{t("irrigation.method")}</label>
        <select id="method" value={method} onChange={(event) => setMethod(event.target.value)}>
          <option value="">{t("irrigation.method_none")}</option>
          {METHODS.map((m) => (
            <option key={m} value={m}>
              {t(`method.${m}`)}
            </option>
          ))}
        </select>
      </div>
      <button className="main" disabled={busy}>
        {t("app.save")}
      </button>
      {done && (
        <p className="notice" role="status">
          {t("irrigation.saved")}{" "}
          <Link href={`/fields/${props.fieldId}?check=1`}>{t("result.again")}</Link>
        </p>
      )}
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
    </form>
  );
}
