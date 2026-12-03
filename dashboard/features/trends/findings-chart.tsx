"use client";

import { useState } from "react";

import { axisFor, type ScanPoint } from "@/lib/trends";
import { formatTime } from "@/lib/format";

// Two series, checked with the dataviz palette validator on the white panel: blue and the console's signal red
// pass the lightness, chroma, colour-blind separation and 3:1 contrast checks.
export const OPEN_COLOR = "#2a78d6";
export const NEW_COLOR = "#A3262A";

const WIDTH = 720;
const HEIGHT = 300;
const MARGIN = { top: 12, right: 8, bottom: 58, left: 34 };
const PLOT_W = WIDTH - MARGIN.left - MARGIN.right;
const PLOT_H = HEIGHT - MARGIN.top - MARGIN.bottom;
const GAP = 2;
const MIN_VISIBLE = 3;

function topRounded(x: number, y: number, w: number, h: number, r: number) {
  const radius = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + radius}Q${x},${y} ${x + radius},${y}H${x + w - radius}Q${x + w},${y} ${x + w},${y + radius}V${y + h}Z`;
}

function shortDate(iso: string) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

const gateWord = { passed: "gate passed", failed: "gate failed", none: "no gate result" } as const;

export function FindingsChart({ points }: { points: ScanPoint[] }) {
  const [active, setActive] = useState<number | null>(null);
  const tallest = Math.max(0, ...points.map((point) => point.open + point.newOrRegressed));
  const axis = axisFor(tallest);
  const slot = PLOT_W / points.length;
  const barWidth = Math.min(44, slot * 0.62);
  const y = (value: number) => MARGIN.top + PLOT_H - (value / axis.ceiling) * PLOT_H;
  const base = MARGIN.top + PLOT_H;
  const shown = active === null ? null : points[active];
  const tooltipLeft = active === null ? 0 : Math.min(88, Math.max(12, ((MARGIN.left + slot * (active + 0.5)) / WIDTH) * 100));

  return (
    <div className="relative">
      <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="h-auto w-full min-w-[30rem]" role="group" aria-label="Findings in each scan, oldest to newest">
        {axis.ticks.map((tick) => (
          <g key={tick}>
            <line x1={MARGIN.left} x2={WIDTH - MARGIN.right} y1={y(tick)} y2={y(tick)} stroke="#D5DEE2" strokeWidth={tick === 0 ? 1.5 : 1} strokeDasharray={tick === 0 ? undefined : "2 4"} />
            <text x={MARGIN.left - 8} y={y(tick) + 4} textAnchor="end" className="fill-muted text-[11px]" style={{ fontVariantNumeric: "tabular-nums" }}>
              {tick}
            </text>
          </g>
        ))}
        {points.map((point, index) => {
          const x = MARGIN.left + slot * index + (slot - barWidth) / 2;
          const openH = point.open > 0 ? Math.max(MIN_VISIBLE, base - y(point.open)) : 0;
          const newH = point.newOrRegressed > 0 ? Math.max(MIN_VISIBLE, base - y(point.newOrRegressed)) : 0;
          const label = `${formatTime(point.createdAt)}: ${point.newOrRegressed} new or regressed, ${point.open} open, ${point.fixed} fixed, ${gateWord[point.gate]}`;
          return (
            <g
              key={point.jobId}
              tabIndex={0}
              role="img"
              aria-label={label}
              onMouseEnter={() => setActive(index)}
              onMouseLeave={() => setActive((current) => (current === index ? null : current))}
              onFocus={() => setActive(index)}
              onBlur={() => setActive((current) => (current === index ? null : current))}
              className="outline-none [&:focus-visible>rect:first-child]:stroke-tide [&:focus-visible>rect:first-child]:stroke-2"
            >
              <rect x={MARGIN.left + slot * index} y={MARGIN.top} width={slot} height={PLOT_H + 44} fill="transparent" stroke="none" rx={6} />
              {openH > 0 ? <path d={topRounded(x, base - openH, barWidth, openH, 4)} fill={OPEN_COLOR} /> : null}
              {newH > 0 ? <path d={topRounded(x, base - openH - (openH > 0 ? GAP : 0) - newH, barWidth, newH, 4)} fill={NEW_COLOR} /> : null}
              <text x={x + barWidth / 2} y={base + 22} textAnchor="middle" className={point.gate === "failed" ? "fill-signal" : point.gate === "passed" ? "fill-moss" : "fill-muted"} style={{ fontSize: 15, fontWeight: 600 }} aria-hidden>
                {point.gate === "passed" ? "✓" : point.gate === "failed" ? "✕" : "–"}
              </text>
            </g>
          );
        })}
        <text x={MARGIN.left} y={HEIGHT - 12} className="fill-muted text-[11px]">
          {shortDate(points[0].createdAt)}
        </text>
        <text x={WIDTH - MARGIN.right} y={HEIGHT - 12} textAnchor="end" className="fill-muted text-[11px]">
          {points.length > 1 ? shortDate(points[points.length - 1].createdAt) : ""}
        </text>
        <text x={WIDTH / 2} y={HEIGHT - 12} textAnchor="middle" className="fill-muted text-[11px]">
          Scans, oldest to newest
        </text>
      </svg>
      </div>
      {shown ? (
        <div
          role="status"
          className="pointer-events-none absolute top-2 z-10 w-52 -translate-x-1/2 rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lift"
          style={{ left: `${tooltipLeft}%` }}
        >
          <p className="font-medium text-ink">{formatTime(shown.createdAt)}</p>
          <p className="text-muted">{shown.scanTypes.map((type) => (type === "sast" ? "Source code" : "Pentest")).join(" and ")}</p>
          <dl className="mt-1.5 grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 text-ink" style={{ fontVariantNumeric: "tabular-nums" }}>
            <dt className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: NEW_COLOR }} aria-hidden />New or regressed</dt>
            <dd className="text-right font-medium">{shown.newOrRegressed}</dd>
            <dt className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: OPEN_COLOR }} aria-hidden />Open</dt>
            <dd className="text-right font-medium">{shown.open}</dd>
            <dt className="pl-3.5 text-muted">Fixed</dt>
            <dd className="text-right">{shown.fixed}</dd>
            <dt className="pl-3.5 text-muted">Suppressed</dt>
            <dd className="text-right">{shown.suppressed}</dd>
          </dl>
          <p className={`mt-1.5 font-medium ${shown.gate === "failed" ? "text-signal" : shown.gate === "passed" ? "text-moss" : "text-muted"}`}>
            {shown.gate === "passed" ? "✓ Gate passed" : shown.gate === "failed" ? "✕ Gate failed" : "No gate result"}
          </p>
        </div>
      ) : null}
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted">
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: NEW_COLOR }} aria-hidden />New or regressed</li>
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: OPEN_COLOR }} aria-hidden />Open</li>
        <li className="text-moss">{"✓"} Gate passed</li>
        <li className="text-signal">{"✕"} Gate failed</li>
      </ul>
    </div>
  );
}
