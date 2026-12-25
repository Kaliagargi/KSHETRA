"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ErrorNote } from "@/components/notices";
import { BoundaryEditor, isReady } from "@/features/boundary-editor";
import { CropQuestion } from "@/features/crop-question";
import { type Sowing, SowingQuestion } from "@/features/sowing-question";
import { apiFetch, errorKey, type FieldIn, newKey } from "@/lib/api";
import { indiaDay } from "@/lib/format";
import { type Corner, toBoundary } from "@/lib/geo";
import { useText } from "@/lib/i18n";
import { clearDraftBoundary, readDraftBoundary, saveDraftBoundary } from "@/lib/saved";
import STATES from "@/lib/states.json";
import { useAction } from "@/lib/use-api";

export function NewFieldForm() {
  const { t } = useText();
  const router = useRouter();
  const { busy, error, run } = useAction();
  const key = useRef("");
  const [corners, setCorners] = useState<Corner[]>([]);
  const [name, setName] = useState("");
  const [crop, setCrop] = useState("");
  const [state, setState] = useState("");
  const [sowing, setSowing] = useState<Sowing>(null);
  const [irrigated, setIrrigated] = useState("");

  useEffect(() => {
    // The phone's storage can only be read after the page has loaded.
    setCorners(readDraftBoundary());
  }, []);
  const draw = (next: Corner[]) => {
    setCorners(next);
    saveDraftBoundary(next);
  };

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    key.current ||= newKey();
    const body: FieldIn = {
      name,
      crop,
      boundary: toBoundary(corners),
      state: state || null,
      sowing_earliest: sowing?.earliest ?? null,
      sowing_latest: sowing?.latest ?? null,
      last_irrigation: irrigated ? { day: irrigated, amount_mm: null } : null,
    };
    let id = "";
    const saved = await run(async () => {
      const options = { method: "POST", body, key: key.current };
      ({ id } = await apiFetch<{ id: string }>("/fields", options));
    });
    if (!saved) {
      key.current = ""; // the form may change, so the next try is a new request
      return;
    }
    clearDraftBoundary();
    router.push(`/fields/${id}?check=1`);
  };

  return (
    <form className="stack" onSubmit={save}>
      <BoundaryEditor corners={corners} onChange={draw} />
      <div className="question">
        <label htmlFor="name">{t("field.name")}</label>
        <input
          id="name"
          value={name}
          required
          maxLength={80}
          onChange={(event) => setName(event.target.value)}
        />
      </div>
      <CropQuestion value={crop} onChange={setCrop} />
      <SowingQuestion onChange={setSowing} />
      <div className="question">
        <label htmlFor="state">{t("field.state")}</label>
        <select id="state" value={state} onChange={(event) => setState(event.target.value)}>
          <option value="">{t("field.state_unknown")}</option>
          {STATES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </div>
      <div className="question">
        <label htmlFor="irrigated">{t("field.last_irrigation")}</label>
        <input
          id="irrigated"
          type="date"
          value={irrigated}
          max={indiaDay()}
          min={indiaDay(364)}
          onChange={(event) => setIrrigated(event.target.value)}
        />
        <p className="hint">{t("field.last_irrigation_hint")}</p>
      </div>
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
      <button className="main" disabled={busy || !isReady(corners)}>
        {t(busy ? "app.saving" : "field.save")}
      </button>
    </form>
  );
}
