import { useEffect, useRef, useState } from "react";
import type { RunTableRow } from "../../api/mlopsApi";
import { formatGain, formatMetric, gain, metricValue, type MainMetric } from "../../utils/mlMetrics";
import { formatDate } from "../../utils/formatDate";
import "./MetricByRun.css";

const FALLBACK_WIDTH = 640;
const HEIGHT = 150;
const PAD = { left: 60, right: 76, top: 14, bottom: 24 };

/**
 * The figure that judges the model, run by run from the oldest to the newest, against
 * the trivial baseline each run measured. One scale, not from zero: what matters is the
 * distance between runs and to the baseline. The table below holds every value.
 */
export function MetricByRun({ rows, metric, best }: { rows: readonly RunTableRow[]; metric: MainMetric; best: string | null }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(FALLBACK_WIDTH);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => entry.contentRect.width && setWidth(entry.contentRect.width));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const points = rows
    .filter((r) => metricValue(r, metric.column) != null)
    .sort((a, b) => (a.started_at ?? "").localeCompare(b.started_at ?? ""))
    .map((row) => ({ row, value: metricValue(row, metric.column)!, base: metricValue(row, metric.baseline) }));
  if (points.length < 2) return null;

  const all = points.flatMap((p) => (p.base == null ? [p.value] : [p.value, p.base]));
  const [min, max] = [Math.min(...all), Math.max(...all)];
  const room = (max - min || Math.abs(max) || 1) * 0.1;
  const [low, high] = [min - room, max + room];
  const x = (i: number) => PAD.left + (i * (width - PAD.left - PAD.right)) / (points.length - 1);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (HEIGHT - PAD.top - PAD.bottom);
  const path = (values: (number | null)[]) =>
    values.map((v, i) => (v == null ? "" : `${i === 0 || values[i - 1] == null ? "M" : "L"}${x(i)},${y(v)}`)).join("");
  const last = points[points.length - 1];
  const shown = at == null ? null : points[at];
  const shownGain = shown && gain(shown.row, metric);
  const name = (row: RunTableRow) => row.run_name ?? row.run_id.slice(0, 8);

  return (
    <figure className="metric-by-run">
      <figcaption>
        <strong>{metric.label}</strong> by run, oldest to newest{metric.lowerIsBetter ? " (lower is better)" : ""}
      </figcaption>
      <div className="metric-by-run__plot" ref={box}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label={`${metric.label} over ${points.length} runs: ${formatMetric(points[0].value)} in the first, ${formatMetric(last.value)} in the latest`}
          onMouseLeave={() => setAt(null)}
          onMouseMove={(e) => {
            const left = e.clientX - e.currentTarget.getBoundingClientRect().left;
            const step = (width - PAD.left - PAD.right) / (points.length - 1);
            setAt(Math.max(0, Math.min(points.length - 1, Math.round((left - PAD.left) / step))));
          }}
        >
          {[max, min].map((v, i) => (
            <g key={i}>
              <line className="metric-by-run__grid" x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
              <text className="metric-by-run__axis" x={PAD.left - 8} y={y(v)} dy="0.32em" textAnchor="end">{formatMetric(v)}</text>
            </g>
          ))}
          {at != null && <line className="metric-by-run__cursor" x1={x(at)} x2={x(at)} y1={PAD.top} y2={HEIGHT - PAD.bottom} />}
          {metric.baseline && <path className="metric-by-run__base" d={path(points.map((p) => p.base))} />}
          <path className="metric-by-run__line" d={path(points.map((p) => p.value))} />
          {points.map((p, i) => (
            <circle key={p.row.run_id} className="metric-by-run__dot" cx={x(i)} cy={y(p.value)} r={at === i || p.row.run_id === best ? 5 : 4} />
          ))}
          {points.map((p, i) =>
            p.row.run_id === best ? (
              <text key="best" className="metric-by-run__label" x={x(i)} y={HEIGHT - 8} textAnchor="middle">Best</text>
            ) : null,
          )}
          {last.base != null && (
            <text className="metric-by-run__label" x={width - PAD.right + 8} y={y(last.base)} dy="0.32em">baseline</text>
          )}
        </svg>
        {shown && at != null && (
          <div className="metric-by-run__tip" style={{ left: Math.min(Math.max(x(at), 90), width - 90) }}>
            <strong>{formatMetric(shown.value)}</strong>
            {shownGain != null && <span>{formatGain(shownGain)} vs baseline</span>}
            <span>{name(shown.row)} · {formatDate(shown.row.started_at ?? undefined)}</span>
          </div>
        )}
      </div>
    </figure>
  );
}
