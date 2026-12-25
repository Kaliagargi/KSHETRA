"use client";

import { useEffect, useRef, useState } from "react";
import { FieldMap } from "@/components/field-map";
import { ErrorNote } from "@/components/notices";
import { areaHectares, type Corner, crossesItself, distanceM, MAX_HA, MIN_HA } from "@/lib/geo";
import { useText } from "@/lib/i18n";

type Props = { corners: Corner[]; onChange: (corners: Corner[]) => void };

/** Whether a drawn shape may be sent. The server checks the same rules again. */
export function isReady(corners: Corner[]): boolean {
  const area = areaHectares(corners);
  return corners.length >= 3 && !crossesItself(corners) && area >= MIN_HA && area <= MAX_HA;
}

export function BoundaryEditor({ corners, onChange }: Props) {
  const { t } = useText();
  const [centre, setCentre] = useState<Corner | null>(null);
  const [noPosition, setNoPosition] = useState(false);
  const area = areaHectares(corners);
  const crossed = crossesItself(corners);

  const findMe = () =>
    navigator.geolocation?.getCurrentPosition(
      ({ coords }) => setCentre([coords.longitude, coords.latitude]),
      () => setNoPosition(true),
      { enableHighAccuracy: true, timeout: 15_000 },
    );

  return (
    <div className="editor">
      <p>{t("draw.help")}</p>
      <div className="row">
        <button type="button" onClick={findMe}>
          {t("draw.find_me")}
        </button>
        <WalkBoundary onChange={onChange} onProblem={() => setNoPosition(true)} />
      </div>
      {noPosition && <ErrorNote text={t("draw.no_position")} />}
      <FieldMap corners={corners} onChange={onChange} centre={centre} />
      <div className="row">
        <button type="button" disabled={!corners.length} onClick={() => onChange(corners.slice(0, -1))}>
          {t("draw.undo")}
        </button>
        <button type="button" disabled={!corners.length} onClick={() => onChange([])}>
          {t("draw.clear")}
        </button>
        <output>
          {corners.length < 3
            ? t("draw.corners", { count: corners.length })
            : t("draw.area", { area: area.toFixed(2) })}
        </output>
      </div>
      {corners.length >= 3 && crossed && <ErrorNote text={t("error.boundary_invalid")} />}
      {corners.length >= 3 && !crossed && !isReady(corners) && (
        <ErrorNote text={t("error.area_out_of_range")} />
      )}
    </div>
  );
}

const STEP_M = 5;
const MAX_ERROR_M = 20;

/** Adds a corner every few metres while the farmer walks around the field. */
function WalkBoundary(props: { onChange: Props["onChange"]; onProblem: () => void }) {
  const { t } = useText();
  const [walking, setWalking] = useState(false);
  const watch = useRef<number | null>(null);

  const stop = () => {
    if (watch.current !== null) navigator.geolocation.clearWatch(watch.current);
    watch.current = null;
    setWalking(false);
  };
  useEffect(() => stop, []);

  const start = () => {
    if (!navigator.geolocation) return props.onProblem();
    let path: Corner[] = [];
    props.onChange(path);
    setWalking(true);
    watch.current = navigator.geolocation.watchPosition(
      ({ coords }) => {
        const here: Corner = [coords.longitude, coords.latitude];
        const last = path.at(-1);
        if (coords.accuracy > MAX_ERROR_M || (last && distanceM(last, here) < STEP_M)) return;
        path = [...path, here];
        props.onChange(path);
      },
      () => {
        stop();
        props.onProblem();
      },
      { enableHighAccuracy: true },
    );
  };
  return (
    <button type="button" aria-pressed={walking} onClick={walking ? stop : start}>
      {t(walking ? "draw.walk_stop" : "draw.walk")}
    </button>
  );
}
