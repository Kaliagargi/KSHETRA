"use client";

import type { Depth } from "@/lib/api";
import { useText } from "@/lib/i18n";

// Rows are as far apart as the depths themselves, but never too close to read.
const ROW_Y: Record<number, number> = { 5: 34, 10: 74, 20: 122, 50: 206, 100: 318 };
const LEFT = 74;
const WIDTH = 236;
const x = (value: number) => LEFT + (value / 100) * WIDTH;

/** A cut through the soil: how wet each depth probably is, with the likely range. */
export function DepthProfile({ depths }: { depths: Depth[] }) {
  const { t } = useText();
  return (
    <figure className="profile">
      <svg viewBox="0 0 330 372" role="img" aria-label={t("depth.title")}>
        <rect className="ground" x={LEFT} y="10" width={WIDTH} height="330" rx="4" />
        {[0, 50, 100].map((value) => (
          <line key={value} className="gridline" x1={x(value)} x2={x(value)} y1="10" y2="340" />
        ))}
        <text className="axis" x={LEFT} y="360">
          {t("depth.dry")}
        </text>
        <text className="axis" x={LEFT + WIDTH} y="360" textAnchor="end">
          {t("depth.wet")}
        </text>
        {depths.map((d) => {
          const y = ROW_Y[d.depth_cm] ?? d.depth_cm * 3;
          return (
            <g key={d.depth_cm}>
              <title>{t("depth.row", rowValues(d))}</title>
              <text className="depth" x={LEFT - 10} y={y + 5} textAnchor="end">
                {t("depth.cm", { depth: d.depth_cm })}
              </text>
              <rect
                className="range"
                x={x(d.low)}
                y={y - 7}
                width={Math.max(2, x(d.high) - x(d.low))}
                height="14"
                rx="4"
              />
              <circle className="estimate" cx={x(d.estimate)} cy={y} r="7" />
            </g>
          );
        })}
      </svg>
      <figcaption>{t("depth.caption")}</figcaption>
      <details>
        <summary>{t("depth.table")}</summary>
        <table>
          <thead>
            <tr>
              <th>{t("depth.depth")}</th>
              <th>{t("depth.wetness")}</th>
              <th>{t("depth.range")}</th>
            </tr>
          </thead>
          <tbody>
            {depths.map((d) => (
              <tr key={d.depth_cm}>
                <td>{t("depth.cm", { depth: d.depth_cm })}</td>
                <td>{Math.round(d.estimate)}</td>
                <td>
                  {Math.round(d.low)}–{Math.round(d.high)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function rowValues(d: Depth) {
  return {
    depth: d.depth_cm,
    estimate: Math.round(d.estimate),
    low: Math.round(d.low),
    high: Math.round(d.high),
  };
}
