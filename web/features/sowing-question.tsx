"use client";

import { useState } from "react";
import { indiaDay } from "@/lib/format";
import { useText } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";

export type Sowing = { earliest: string; latest: string } | null;
type Kind = "exact" | "about" | "unknown";
const KINDS: Kind[] = ["exact", "about", "unknown"];
const PARTS = [
  ["01", "10", "sowing.early"],
  ["11", "20", "sowing.middle"],
  ["21", "28", "sowing.late"],
] as const;

/** An exact day, about ten days, or "I don't know". Nobody has to guess a date. */
export function SowingQuestion({ onChange }: { onChange: (sowing: Sowing) => void }) {
  const { t } = useText();
  const [kind, setKind] = useState<Kind>("unknown");
  const [day, setDay] = useState("");
  const [month, setMonth] = useState("");
  const [part, setPart] = useState(0);
  const today = indiaDay();

  const tell = (next: { kind?: Kind; day?: string; month?: string; part?: number }) => {
    const now = { kind, day, month, part, ...next };
    if (now.kind === "exact" && now.day) onChange({ earliest: now.day, latest: now.day });
    else if (now.kind === "about" && now.month) {
      const [first, last] = PARTS[now.part]!;
      const latest = `${now.month}-${last}`;
      onChange({ earliest: `${now.month}-${first}`, latest: latest > today ? today : latest });
    } else onChange(null);
  };

  return (
    <fieldset className="question">
      <legend>{t("sowing.question")}</legend>
      {KINDS.map((k) => (
        <label key={k} className="choice">
          <input
            type="radio"
            name="sowing"
            checked={kind === k}
            onChange={() => {
              setKind(k);
              tell({ kind: k });
            }}
          />
          {t(`sowing.${k}` as MessageKey)}
        </label>
      ))}
      {kind === "exact" && (
        <input
          type="date"
          aria-label={t("sowing.exact")}
          value={day}
          max={today}
          min={indiaDay(364)}
          onChange={(event) => {
            setDay(event.target.value);
            tell({ day: event.target.value });
          }}
        />
      )}
      {kind === "about" && (
        <div className="row">
          <select
            aria-label={t("sowing.part")}
            value={part}
            onChange={(event) => {
              setPart(Number(event.target.value));
              tell({ part: Number(event.target.value) });
            }}
          >
            {PARTS.map(([, , key], i) => (
              <option key={key} value={i}>
                {t(key)}
              </option>
            ))}
          </select>
          <MonthSelect
            value={month}
            onChange={(next) => {
              setMonth(next);
              tell({ month: next });
            }}
          />
        </div>
      )}
    </fieldset>
  );
}

/** The last eleven months, because some phones have no month picker. */
function MonthSelect(props: { value: string; onChange: (month: string) => void }) {
  const { language, t } = useText();
  const [year, month] = indiaDay().split("-").map(Number) as [number, number];
  const months = Array.from({ length: 11 }, (_, i) => new Date(Date.UTC(year, month - 1 - i, 1)));
  const name = new Intl.DateTimeFormat(language === "hi" ? "hi-IN" : "en-IN", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  return (
    <select
      aria-label={t("sowing.month")}
      value={props.value}
      onChange={(event) => props.onChange(event.target.value)}
    >
      <option value="">{t("sowing.month")}</option>
      {months.map((m) => (
        <option key={m.getTime()} value={m.toISOString().slice(0, 7)}>
          {name.format(m)}
        </option>
      ))}
    </select>
  );
}
