"use client";

import { useEffect, useState } from "react";
import { apiFetch, type CropMatch } from "@/lib/api";
import { useText } from "@/lib/i18n";

/** The farmer writes any name; the app says which crop it understood. */
export function CropQuestion(props: { value: string; onChange: (name: string) => void }) {
  const { value, onChange } = props;
  const { t } = useText();
  const [answer, setAnswer] = useState<{ name: string; match: CropMatch } | null>(null);
  const name = value.trim();

  useEffect(() => {
    if (name.length < 2) return;
    let left = false;
    const timer = setTimeout(async () => {
      try {
        const match = await apiFetch<CropMatch>(`/crops?name=${encodeURIComponent(name)}`);
        if (!left) setAnswer({ name, match });
      } catch {
        // The name is checked again when the form is sent.
      }
    }, 400);
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, [name]);

  const match = answer?.name === name ? answer.match : null;
  return (
    <div className="question">
      <label htmlFor="crop">{t("crop.question")}</label>
      <input
        id="crop"
        value={value}
        maxLength={60}
        required
        autoComplete="off"
        placeholder={t("crop.example")}
        onChange={(event) => onChange(event.target.value)}
      />
      <div aria-live="polite">
        {match?.sure && <p className="hint">{t("crop.sure", { crop: match.sure.name })}</p>}
        {match && !match.sure && match.did_you_mean.length > 0 && (
          <div className="row">
            <span>{t("crop.did_you_mean")}</span>
            {match.did_you_mean.map((crop) => (
              <button key={crop.id} type="button" onClick={() => onChange(crop.name)}>
                {crop.name}
              </button>
            ))}
          </div>
        )}
        {match && !match.sure && <p className="hint">{t("crop.new")}</p>}
      </div>
    </div>
  );
}
