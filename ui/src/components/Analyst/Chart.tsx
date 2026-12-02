import type { Chart, ResultColumn } from "../../api/analystApi";

/** A number as people read it: thousands separated, at most two decimals. */
export function formatValue(value: unknown, column?: ResultColumn): string {
  if (value == null) return "—";
  if (typeof value === "number") {
    const text = value.toLocaleString(undefined, { maximumFractionDigits: Math.abs(value) < 10 ? 2 : 1 });
    if (column?.role === "change") return `${value < 0 ? "▼" : value > 0 ? "▲" : ""} ${Math.abs(value).toLocaleString(undefined, { maximumFractionDigits: 1 })} %`.trim();
    if (column?.role === "share") return `${text} %`;
    return text;
  }
  return String(value);
}

const asNumber = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const SERIES = 6;

interface Props {
  chart: Chart;
  columns: ResultColumn[];
  rows: unknown[][];
}

function describe(chart: Chart, columns: ResultColumn[], rows: unknown[][]): string {
  const x = columns.findIndex((c) => c.name === chart.x);
  const first = columns.findIndex((c) => c.name === chart.series[0]);
  const points = rows.slice(0, 12).map((r) => `${String(r[x])} ${formatValue(r[first], columns[first])}`).join(", ");
  const kind = { bar: "Bar chart", line: "Line chart", pie: "Pie chart" }[chart.type];
  return `${kind} of ${chart.series.join(" and ")} by ${chart.x}: ${points}${rows.length > 12 ? ", …" : ""}`;
}

function Bars({ chart, columns, rows }: Props) {
  const x = columns.findIndex((c) => c.name === chart.x);
  const series = chart.series.map((name) => columns.findIndex((c) => c.name === name)).filter((i) => i >= 0);
  const top = Math.max(1e-9, ...rows.flatMap((r) => series.map((i) => Math.abs(asNumber(r[i])))));
  return (
    <div className="ask-bars">
      {series.length > 1 && (
        <div className="ask-legend" aria-hidden="true">
          {series.map((i, k) => <span key={i}><i className={`ask-swatch ask-c${k + 1}`} />{columns[i].name}</span>)}
        </div>
      )}
      {rows.map((r, n) => (
        <div key={n} className="ask-bar-row">
          <span className="ask-bar-label">{String(r[x] ?? "—")}</span>
          <div className="ask-bar-group">
            {series.map((i, k) => (
              <div key={i} className="ask-bar-line">
                <span className="ask-bar-track">
                  <span className={`ask-bar ask-c${k + 1}`} style={{ width: `${Math.max(0.5, (Math.abs(asNumber(r[i])) / top) * 100)}%` }} />
                </span>
                <span className="ask-bar-value">{formatValue(r[i], columns[i])}</span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function Lines({ chart, columns, rows }: Props) {
  const x = columns.findIndex((c) => c.name === chart.x);
  const labels = Array.from(new Set(rows.map((r) => String(r[x]))));
  let lines: { name: string; values: (number | null)[] }[];
  if (chart.group) {
    const g = columns.findIndex((c) => c.name === chart.group);
    const y = columns.findIndex((c) => c.name === chart.series[0]);
    const groups = Array.from(new Set(rows.map((r) => String(r[g])))).slice(0, SERIES);
    lines = groups.map((name) => ({
      name,
      values: labels.map((l) => {
        const row = rows.find((r) => String(r[x]) === l && String(r[g]) === name);
        return row && typeof row[y] === "number" ? (row[y] as number) : null;
      }),
    }));
  } else {
    lines = chart.series.slice(0, SERIES).map((name) => {
      const y = columns.findIndex((c) => c.name === name);
      return { name, values: labels.map((l) => {
        const row = rows.find((r) => String(r[x]) === l);
        return row && typeof row[y] === "number" ? (row[y] as number) : null;
      }) };
    });
  }
  const all = lines.flatMap((l) => l.values.filter((v): v is number => v != null));
  const max = Math.max(0, ...all);
  const min = Math.min(0, ...all);
  const W = 760, H = 200, left = 56, bottom = 24, top = 10;
  const px = (i: number) => left + (labels.length < 2 ? (W - left) / 2 : (i * (W - left - 12)) / (labels.length - 1));
  const py = (v: number) => top + (H - top - bottom) * (1 - (v - min) / (max - min || 1));
  // At most 8 ticks; a first-of-month date reads as its month ("2025-03").
  const every = Math.max(1, Math.ceil(labels.length / 8));
  const tick = (l: string) => (/^\d{4}-\d{2}-01/.test(l) ? l.slice(0, 7) : l.slice(0, 10));
  return (
    <div className="ask-lines">
      {lines.length > 1 && (
        <div className="ask-legend" aria-hidden="true">
          {lines.map((l, k) => <span key={l.name}><i className={`ask-swatch ask-c${k + 1}`} />{l.name}</span>)}
        </div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} className="ask-svg" aria-hidden="true" preserveAspectRatio="xMinYMin meet">
        {[min, (min + max) / 2, max].map((v) => (
          <g key={v}>
            <line x1={left} x2={W} y1={py(v)} y2={py(v)} className="ask-grid" />
            <text x={left - 6} y={py(v) + 4} textAnchor="end" className="ask-axis">{formatValue(Math.round(v))}</text>
          </g>
        ))}
        {lines.map((l, k) => (
          <g key={l.name} className={`ask-c${k + 1}`}>
            <polyline fill="none" strokeWidth={2.5} stroke="currentColor"
              points={l.values.map((v, i) => (v == null ? null : `${px(i)},${py(v)}`)).filter(Boolean).join(" ")} />
            {l.values.map((v, i) => (v == null ? null : <circle key={i} cx={px(i)} cy={py(v)} r={3.5} fill="currentColor" />))}
          </g>
        ))}
        {labels.map((l, i) => (i % every === 0 ? <text key={l} x={px(i)} y={H - 6} textAnchor="middle" className="ask-axis">{tick(l)}</text> : null))}
      </svg>
    </div>
  );
}

function Pie({ chart, columns, rows }: Props) {
  const x = columns.findIndex((c) => c.name === chart.x);
  const y = columns.findIndex((c) => c.name === chart.series[0]);
  const values = rows.map((r) => Math.max(0, asNumber(r[y])));
  const total = values.reduce((a, b) => a + b, 0) || 1;
  const R = 80, C = 90;
  // Where each slice starts: the shares before it, from twelve o'clock.
  const starts = values.map((_, i) => -Math.PI / 2 + (values.slice(0, i).reduce((a, b) => a + b, 0) / total) * Math.PI * 2);
  const slices = values.map((v, i) => {
    const sweep = (v / total) * Math.PI * 2;
    const start = starts[i];
    const end = start + sweep;
    const [x1, y1, x2, y2] = [C + R * Math.cos(start), C + R * Math.sin(start), C + R * Math.cos(end), C + R * Math.sin(end)];
    const d = sweep >= Math.PI * 2 - 1e-6
      ? `M ${C - R} ${C} a ${R} ${R} 0 1 0 ${2 * R} 0 a ${R} ${R} 0 1 0 ${-2 * R} 0`
      : `M ${C} ${C} L ${x1} ${y1} A ${R} ${R} 0 ${sweep > Math.PI ? 1 : 0} 1 ${x2} ${y2} Z`;
    return <path key={i} d={d} className={`ask-c${(i % SERIES) + 1}`} fill="currentColor" stroke="var(--surface)" strokeWidth={2} />;
  });
  return (
    <div className="ask-pie">
      <svg viewBox="0 0 180 180" width={180} height={180} aria-hidden="true">{slices}</svg>
      <ul className="ask-legend is-column" aria-hidden="true">
        {rows.map((r, i) => (
          <li key={i}><i className={`ask-swatch ask-c${(i % SERIES) + 1}`} />{String(r[x])} · {formatValue(r[y], columns[y])} ({((values[i] / total) * 100).toFixed(1)} %)</li>
        ))}
      </ul>
    </div>
  );
}

/** The chart the server chose for this answer (it never draws one for a single number). */
export function AnswerChart(props: Props) {
  const { chart, columns, rows } = props;
  return (
    <div role="img" aria-label={describe(chart, columns, rows)} className="ask-chart">
      {chart.type === "bar" && <Bars {...props} />}
      {chart.type === "line" && <Lines {...props} />}
      {chart.type === "pie" && <Pie {...props} />}
    </div>
  );
}

export function ResultTable({ columns, rows }: { columns: ResultColumn[]; rows: unknown[][] }) {
  return (
    <div className="ask-table-box">
      <table className="ask-table">
        <thead>
          <tr>{columns.map((c) => <th key={c.name} scope="col" className={c.role === "dimension" || c.role === "time" ? "" : "is-num"}>{c.name}{c.unit && c.role !== "change" && c.role !== "share" ? ` (${c.unit})` : ""}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, n) => (
            <tr key={n}>
              {columns.map((c, i) => (
                <td key={c.name} className={`${c.role === "dimension" || c.role === "time" ? "" : "is-num"}${c.role === "change" && typeof r[i] === "number" ? ((r[i] as number) < 0 ? " is-down" : " is-up") : ""}`}>
                  {formatValue(r[i], c)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
