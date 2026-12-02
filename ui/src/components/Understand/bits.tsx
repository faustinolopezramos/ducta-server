import type { ColumnProfile, Definition, Revision } from "../../api/understandApi";
import { understandText as t } from "../../i18n/understand.en";

export const num = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString());
export const pct = (rate: number | null | undefined) =>
  rate == null ? "—" : `${(rate * 100).toFixed(rate > 0 && rate < 0.01 ? 2 : 1).replace(/\.0+$/, "")} %`;

export function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (!Number.isFinite(minutes) || minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

/** A status word with its tone (approved, AI suggestion, draft, needs review…). */
export function Chip({ status, children }: { status: string; children?: React.ReactNode }) {
  return <span className={`und-chip und-chip--${status}`}>{children ?? t.status[status] ?? status}</span>;
}

/** The chip a definition shows: its official state, or what is pending. */
export function definitionStatus(d: Definition): string {
  if (d.state === "deprecated") return "deprecated";
  if (d.state === "stale") return "stale";
  if (d.current && d.current.status !== "approved" && d.current.status !== "rejected") return d.current.status;
  return d.approved ? "approved" : (d.current?.status ?? "draft");
}

export function Histogram({ column }: { column: ColumnProfile }) {
  const bins = column.histogram ?? [];
  if (!bins.length) return null;
  const top = Math.max(...bins.map((b) => b.count), 1);
  return (
    <div className="und-hist" aria-hidden="true">
      {bins.map((b, i) => (
        <span key={i} style={{ height: `${Math.max(1, Math.round((b.count / top) * 24))}px` }} />
      ))}
    </div>
  );
}

export function rangeOf(c: ColumnProfile): string {
  if (c.pii) return "—";
  if (c.kind === "numeric" && c.minimum != null) return `${num(c.minimum)} → ${num(c.maximum)}`;
  if (c.kind === "temporal" && c.min_text) return `${c.min_text.slice(0, 10)} → ${(c.max_text ?? "").slice(0, 10)}`;
  if (c.min_length != null) return `${c.min_length} → ${c.max_length} characters`;
  return "—";
}

export function distributionOf(c: ColumnProfile, rows: number): React.ReactNode {
  if (c.pii) return <span className="und-dim">{t.hiddenPii}</span>;
  if (c.histogram?.length) return <Histogram column={c} />;
  if (c.distinct_count != null && c.distinct_count === rows && rows > 0) return <span className="und-dim">{t.allDifferent}</span>;
  const top = Object.entries(c.top_values ?? {})[0];
  if (top && rows) return <span className="und-dim">"{top[0]}" {pct(top[1] / rows)}</span>;
  return <span className="und-dim">—</span>;
}

export const who = (r: Revision | null | undefined) =>
  r ? (r.origin === "ai" ? `${t.ai} (${r.model ?? "model"})` : (r.author ?? "—")) : "—";
