import { useMemo, useState } from "react";
import { IconPencil } from "@tabler/icons-react";
import {
  problemsOf,
  useCreateDefinition,
  useDictionary,
  useProfile,
  useProfileDataset,
  useReviseDefinition,
  useUnderstandDatasets,
  type ColumnProfile,
  type DictionaryRow,
  type UnderstandDataset,
} from "../../api/understandApi";
import { usePermission } from "../../hooks/usePermission";
import { PermittedButton } from "../ui/PermittedButton";
import { understandText as t } from "../../i18n/understand.en";
import { Chip, ago, distributionOf, num, pct, rangeOf } from "./bits";

function notWritten(d: UnderstandDataset): boolean {
  return /has not been written/.test(d.reason ?? "");
}

function sub(d: UnderstandDataset): string {
  // The full reason is on the row's title and in the detail pane; the list stays short.
  if (!d.readable) return notWritten(d) ? t.notWrittenYet : t.notReadable;
  if (!d.profile) return t.notProfiled;
  return d.profile.current ? t.profiledAgo(num(d.profile.rows), ago(d.profile.created_at)) : t.changedSince(num(d.profile.rows));
}

/** The meaning of one column: the approved description, or a field to propose one. */
function Meaning({ projectId, dataset, row }: { projectId: string; dataset: string; row: DictionaryRow | undefined }) {
  const canWrite = usePermission("semantic.write");
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const create = useCreateDefinition(projectId);
  const revise = useReviseDefinition(projectId);
  const column = row?.column ?? "";
  const busy = create.isPending || revise.isPending;
  const error = create.error ?? revise.error;
  const save = () => {
    const body = { dataset, column, description: text.trim() };
    const done = { onSuccess: () => setEditing(false) };
    if (row?.definition_id) revise.mutate({ id: row.definition_id, body }, done);
    else create.mutate({ kind: "column", name: `${dataset}.${column}`, body }, done);
  };
  if (editing) {
    return (
      <div className="und-inline">
        <input aria-label={t.descriptionOf(column)} value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" className="und-link" onClick={save} disabled={busy || !text.trim()}>{t.save}</button>
        <button type="button" className="und-link" onClick={() => setEditing(false)}>{t.cancel}</button>
        {error && <p role="alert" className="und-error">{problemsOf(error).join("; ")}</p>}
      </div>
    );
  }
  const status = row?.description_status;
  if (row?.description) {
    return <>{row.description} <Chip status="approved" /></>;
  }
  return (
    <>
      {status === "pending" && <Chip status="pending" />}
      {canWrite && (
        // Quiet until wanted: a dash, with a pencil that appears on hover.
        <button type="button" className="und-add-desc" aria-label={t.addDescription} title={t.addDescription}
          onClick={() => { setText(""); setEditing(true); }}>
          <span aria-hidden="true">—</span>
          <IconPencil size={13} aria-hidden="true" />
        </button>
      )}
    </>
  );
}

function Profile({ projectId, dataset }: { projectId: string; dataset: UnderstandDataset }) {
  const { data: stored, isLoading } = useProfile(projectId, dataset.name);
  const { data: dict } = useDictionary(projectId);
  const run = useProfileDataset(projectId);
  const rows = useMemo(() => {
    const out: Record<string, DictionaryRow> = {};
    for (const r of dict?.rows ?? []) if (r.dataset === dataset.name) out[r.column] = r;
    return out;
  }, [dict, dataset.name]);

  const action = (
    <PermittedButton
      permission="understand.run"
      variant={stored ? "secondary" : "primary"}
      disabled={!dataset.readable || run.isPending}
      onClick={() => run.mutate({ dataset: dataset.name, force: !!stored })}
    >
      {run.isPending ? t.profiling : stored ? t.profileAgain : t.profileThis}
    </PermittedButton>
  );
  if (isLoading) return null;
  if (!stored) {
    return (
      <section className="und-main" aria-label={dataset.name}>
        <div className="und-card">
          <h2>{dataset.name}</h2>
          <p className="und-muted">{dataset.readable ? t.notProfiled : `${t.notReadable}: ${dataset.reason}`}</p>
          <div className="und-actions">{action}</div>
          {run.isError && <p role="alert" className="und-error">{problemsOf(run.error).join("; ")}</p>}
        </div>
      </section>
    );
  }
  const p = stored.profile;
  const key = p.columns.find((c) => c.is_key_candidate && rows[c.name]?.role === "identifier") ?? p.columns.find((c) => c.is_key_candidate);
  const types = (kind: ColumnProfile["kind"]) => p.columns.filter((c) => c.kind === kind).length;
  const findings = p.columns.flatMap((c) => c.anomalies.map((a) => ({ column: c.name, ...a })));
  const duplicateFindings = p.duplicate_rows ? [{ column: "", kind: "duplicates", detail: `${num(p.duplicate_rows)} rows repeat another row in every column.` }] : [];
  return (
    <section aria-label={`Profile of ${dataset.name}`} className="und-main">
      <div className="und-actions">
        <h2 className="und-grow und-title">{dataset.name}</h2>
        {action}
      </div>
      {run.isError && <p role="alert" className="und-error">{problemsOf(run.error).join("; ")}</p>}
      <div className="und-stats">
        <div className="und-stat"><span>{t.rows}</span><strong>{num(p.row_count)}</strong><small>{p.sampled ? t.estimated(num(p.sample_rows)) : t.exact}</small></div>
        <div className="und-stat"><span>{t.columns}</span><strong>{p.column_count}</strong><small>{types("temporal")} dates · {types("numeric")} numbers</small></div>
        <div className="und-stat"><span>{t.duplicates}</span><strong>{num(p.duplicate_rows)}</strong><small>{p.row_count && p.duplicate_rows != null ? pct(p.duplicate_rows / p.row_count) : ""}</small></div>
        <div className="und-stat"><span>{t.key}</span><strong className="is-mono">{key?.name ?? t.noKey}</strong><small>{key ? t.keyHint : ""}</small></div>
        <div className="und-stat"><span>{t.findings}</span><strong className={findings.length + duplicateFindings.length ? "is-warn" : undefined}>{findings.length + duplicateFindings.length}</strong><small>{t.findingsHint}</small></div>
      </div>
      <div className="und-table-box">
        <table className="und-table">
          <thead>
            <tr>
              {Object.values(t.col).map((h) => <th key={h} scope="col">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {p.columns.map((c) => {
              const row = rows[c.name];
              return (
                <tr key={c.name}>
                  <td className="und-mono">{c.name}</td>
                  <td>{t.role[row?.role ?? ""] ?? "—"}{row?.relationships?.length ? <span className="und-dim"> · {row.relationships.join(", ")}</span> : null}{c.pii ? <span className="und-dim"> · personal data</span> : null}</td>
                  <td>{pct(c.null_rate)}</td>
                  <td>{num(c.distinct_count)}</td>
                  <td className="und-dim">{rangeOf(c)}</td>
                  <td>{distributionOf(c, p.sampled ? (p.sample_rows ?? p.row_count) : p.row_count)}</td>
                  <td><Meaning projectId={projectId} dataset={dataset.name} row={row} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="und-card">
        <h2>{t.findings}</h2>
        {findings.length + duplicateFindings.length === 0 && <p className="und-muted">{t.noFindings}</p>}
        {[...findings, ...duplicateFindings].map((f, i) => (
          <div key={i} className="und-finding">
            <strong>{t.findingKind[f.kind] ?? (f.kind === "duplicates" ? t.duplicates : f.kind)}</strong>
            <span>{f.column ? `${f.column}: ` : ""}{f.detail}</span>
          </div>
        ))}
        {p.gaps.length > 0 && <p className="und-muted">{p.gaps.join("; ")}</p>}
      </div>
    </section>
  );
}

/** Tables on the left; the selected one's profile and dictionary on the right. */
export function DataTab({ projectId, selected, onSelect }: { projectId: string; selected: string | null; onSelect: (name: string) => void }) {
  const { data: datasets = [], isLoading } = useUnderstandDatasets(projectId);
  const { data: dict } = useDictionary(projectId);
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  // Profiled tables first, then readable ones, then those that cannot be read here.
  const rank = (d: UnderstandDataset) => (d.profile ? 0 : d.readable ? 1 : 2);
  const shown = [...datasets].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name)).filter(
    (d) => !q || d.name.toLowerCase().includes(q) || (dict?.rows ?? []).some((r) => r.dataset === d.name && r.column.toLowerCase().includes(q)),
  );
  const current = datasets.find((d) => d.name === selected) ?? shown.find((d) => d.profile) ?? shown[0];
  if (isLoading) return null;
  if (!datasets.length) return <p className="und-muted">{t.noTables}</p>;
  return (
    <div className="und-layout">
      <aside className="und-side" aria-label={t.tables}>
        <label htmlFor="und-q" className="und-label">{t.tables}</label>
        <input id="und-q" type="search" className="und-search" placeholder={t.search} value={query} onChange={(e) => setQuery(e.target.value)} />
        {datasets.filter(notWritten).length > 1 && (
          <p className="und-muted und-side__note">{t.someNotWritten(datasets.filter(notWritten).length)}</p>
        )}
        {shown.map((d) => (
          <button
            key={d.name}
            type="button"
            className={`und-item${current?.name === d.name ? " is-active" : ""}`}
            aria-current={current?.name === d.name ? "true" : undefined}
            onClick={() => onSelect(d.name)}
            title={d.readable ? undefined : d.reason ?? undefined}
          >
            <span className="und-item__name">{d.name}</span>
            <span className="und-item__sub">{sub(d)}</span>
          </button>
        ))}
      </aside>
      {current && <Profile key={current.name} projectId={projectId} dataset={current} />}
    </div>
  );
}
