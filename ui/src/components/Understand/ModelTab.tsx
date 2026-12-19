import { useMemo, useState } from "react";
import {
  problemsOf,
  useCreateDefinition,
  useDefinition,
  useDeprecate,
  useDictionary,
  useReviseDefinition,
  useSemantic,
  type Definition,
  type Kind,
} from "../../api/understandApi";
import { IconMath } from "@tabler/icons-react";
import { EmptyState } from "../ui/EmptyState";
import { PermittedButton } from "../ui/PermittedButton";
import { understandText as t } from "../../i18n/understand.en";
import { Chip, definitionStatus, who } from "./bits";
import "./ModelTab.styles.css";

const GROUPS: Kind[] = ["metric", "kpi", "dimension", "entity", "rule", "synonym", "context", "column"];
const AGGREGATIONS = ["sum", "count", "count_distinct", "avg", "min", "max"] as const;
const AGG_LABEL: Record<string, string> = { sum: "Sum of", count: "Count of rows", count_distinct: "Count of different", avg: "Average of", min: "Lowest", max: "Highest" };
const OPS = ["=", "!=", "<", "<=", ">", ">=", "in", "not_in", "is_null", "not_null"] as const;
const PERIODS = ["day", "week", "month", "quarter", "year"] as const;

interface Filter { column: string; op: string; value: string }

const list = (text: string) => text.split(",").map((s) => s.trim()).filter(Boolean);
const scalar = (text: string): string | number | boolean => {
  const v = text.trim();
  if (v === "true" || v === "false") return v === "true";
  return v !== "" && !Number.isNaN(Number(v)) ? Number(v) : v;
};

function toBody(kind: Kind, f: Record<string, string>, filters: Filter[]): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  const set = (key: string, value: unknown) => {
    if (value !== "" && value != null && !(Array.isArray(value) && !value.length)) body[key] = value;
  };
  set("description", f.description?.trim());
  if (kind === "metric") {
    set("unit", f.unit?.trim());
    set("synonyms", list(f.synonyms ?? ""));
    if (f.mode === "derived") set("expression", f.expression?.trim());
    else {
      set("aggregation", f.aggregation || "sum");
      set("dataset", f.dataset);
      if (f.aggregation !== "count") set("column", f.column);
      set("time_column", f.time_column);
      set("filters", filters.filter((x) => x.column && x.op).map((x) => ({
        column: x.column,
        op: x.op,
        ...(x.op === "is_null" || x.op === "not_null" ? {} : { value: x.op === "in" || x.op === "not_in" ? list(x.value).map(scalar) : scalar(x.value) }),
      })));
    }
  } else if (kind === "kpi") {
    set("metric", f.metric);
    set("target", f.target === "" || f.target == null ? undefined : Number(f.target));
    set("direction", f.direction || "up");
    set("period", f.period || "month");
  } else if (kind === "dimension") {
    set("dataset", f.dataset);
    if (f.levels?.trim()) set("levels", list(f.levels));
    else set("column", f.column);
  } else if (kind === "entity") {
    set("dataset", f.dataset);
    set("key", list(f.key ?? ""));
  } else if (kind === "rule") {
    set("dataset", f.dataset);
    if (f.checkType?.trim()) {
      let params: unknown = {};
      try { params = f.checkParams?.trim() ? JSON.parse(f.checkParams) : {}; } catch { params = f.checkParams; }
      body.check = { [f.checkType.trim()]: params };
    }
  } else if (kind === "synonym") {
    set("targets", list(f.targets ?? ""));
  } else if (kind === "context") {
    set("entity", f.entity?.trim());
  } else if (kind === "column") {
    set("dataset", f.dataset);
    set("column", f.column);
    set("classification", f.classification);
  }
  return body;
}

function fromBody(kind: Kind, b: Record<string, unknown>): { form: Record<string, string>; filters: Filter[] } {
  const s = (v: unknown) => (v == null ? "" : Array.isArray(v) ? v.join(", ") : String(v));
  const form: Record<string, string> = {};
  for (const [k, v] of Object.entries(b)) if (k !== "filters" && k !== "check") form[k] = s(v);
  if (kind === "metric") form.mode = b.expression ? "derived" : "simple";
  if (kind === "rule" && b.check && typeof b.check === "object") {
    const [[type, params]] = Object.entries(b.check as Record<string, unknown>);
    form.checkType = type;
    form.checkParams = JSON.stringify(params);
  }
  const filters = ((b.filters as { column: string; op: string; value?: unknown }[]) ?? []).map((x) => ({ column: x.column, op: x.op, value: s(x.value) }));
  return { form, filters };
}

function Field({ id, label, wide, children }: { id: string; label: string; wide?: boolean; children: React.ReactNode }) {
  return (
    <div className={`und-field${wide ? " is-wide" : ""}`}>
      <label htmlFor={id}>{label}</label>
      {children}
    </div>
  );
}

function Editor({ projectId, definition, kind, columns, dates, metrics, onSaved }: {
  projectId: string;
  definition: Definition | null;
  kind: Kind;
  columns: Record<string, string[]>;
  /** The columns of each dataset that hold dates (a metric's date column is one of them). */
  dates: Record<string, string[]>;
  metrics: string[];
  onSaved: (d: Definition) => void;
}) {
  // The editor is keyed by definition and revision, so it starts again from a new revision.
  const [initial] = useState(() => fromBody(kind, definition?.current?.body ?? {}));
  const [newKind, setNewKind] = useState<Kind>(kind);
  const k = definition ? definition.kind : newKind;
  const [name, setName] = useState(definition?.name ?? "");
  const [form, setForm] = useState<Record<string, string>>(initial.form);
  const [filters, setFilters] = useState<Filter[]>(initial.filters);
  const [reason, setReason] = useState("");
  const [history, setHistory] = useState(false);
  const create = useCreateDefinition(projectId);
  const revise = useReviseDefinition(projectId);
  const retire = useDeprecate(projectId);
  const full = useDefinition(projectId, history && definition ? definition.id : null).data;
  const v = (key: string) => form[key] ?? "";
  const on = (key: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setForm({ ...form, [key]: e.target.value });
  const datasets = Object.keys(columns);
  const cols = columns[v("dataset")] ?? [];
  const error = create.error ?? revise.error ?? retire.error;
  const busy = create.isPending || revise.isPending;

  const save = () => {
    const body = toBody(k, form, filters);
    if (definition) revise.mutate({ id: definition.id, body, reason: reason || undefined }, { onSuccess: onSaved });
    else create.mutate({ kind: k, name: name.trim(), body, reason: reason || undefined }, { onSuccess: onSaved });
  };
  const datasetSelect = (optional = false) => (
    <Field id="und-dataset" label={t.dataset}>
      <select id="und-dataset" value={v("dataset")} onChange={on("dataset")}>
        <option value="">{optional ? "—" : ""}</option>
        {datasets.map((d) => <option key={d} value={d}>{d}</option>)}
      </select>
    </Field>
  );
  const columnSelect = (key = "column", label = t.column) => (
    <Field id={`und-${key}`} label={label}>
      <select id={`und-${key}`} value={v(key)} onChange={on(key)}>
        <option value="" />
        {cols.map((c) => <option key={c} value={c}>{c}</option>)}
      </select>
    </Field>
  );

  return (
    <form className="und-card" onSubmit={(e) => { e.preventDefault(); save(); }} aria-label={definition?.name ?? t.newDefinition}>
      <div className="und-form">
        <Field id="und-name" label={t.name}>
          <input id="und-name" value={name} onChange={(e) => setName(e.target.value)} readOnly={!!definition} />
        </Field>
        {definition ? (
          <Field id="und-kind" label={t.kind}><input id="und-kind" value={t.kindLabel[k]} readOnly /></Field>
        ) : (
          <Field id="und-kind" label={t.kind}>
            <select id="und-kind" value={newKind} onChange={(e) => setNewKind(e.target.value as Kind)}>
              {GROUPS.map((g) => <option key={g} value={g}>{t.kindLabel[g]}</option>)}
            </select>
          </Field>
        )}
        <Field id="und-description" label={k === "rule" || k === "context" ? t.meaning : t.meaning} wide>
          <textarea id="und-description" rows={2} value={v("description")} onChange={on("description")} />
        </Field>

        {k === "metric" && (
          <>
            <Field id="und-mode" label={t.metricType}>
              <select id="und-mode" value={v("mode") || "simple"} onChange={on("mode")}>
                <option value="simple">{t.fromColumn}</option>
                <option value="derived">{t.derived}</option>
              </select>
            </Field>
            <Field id="und-unit" label={t.unit}><input id="und-unit" value={v("unit")} onChange={on("unit")} /></Field>
            {v("mode") === "derived" ? (
              <Field id="und-expression" label={t.expression} wide>
                <input id="und-expression" value={v("expression")} onChange={on("expression")} placeholder={t.expressionHint} />
              </Field>
            ) : (
              <>
                <Field id="und-aggregation" label={t.calculation}>
                  <select id="und-aggregation" value={v("aggregation") || "sum"} onChange={on("aggregation")}>
                    {AGGREGATIONS.map((a) => <option key={a} value={a}>{AGG_LABEL[a]}</option>)}
                  </select>
                </Field>
                {datasetSelect()}
                {v("aggregation") !== "count" && columnSelect()}
                <div className="und-field is-wide und-datefield">
                  <label htmlFor="und-time_column">{t.dateColumn}</label>
                  <select id="und-time_column" value={v("time_column")} onChange={on("time_column")} aria-describedby="und-time_column-hint">
                    <option value="">{t.noDate}</option>
                    {(dates[v("dataset")] ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <small id="und-time_column-hint" className="und-muted">{t.dateColumnHint}</small>
                </div>
                <fieldset className="und-field is-wide model-tab__s1" >
                  <legend className="und-label">{t.onlyRows}</legend>
                  {filters.map((x, i) => (
                    <div key={i} className="und-filter">
                      <select aria-label={`${t.column} ${i + 1}`} value={x.column} onChange={(e) => setFilters(filters.map((y, j) => (j === i ? { ...y, column: e.target.value } : y)))}>
                        <option value="" />
                        {cols.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                      <select aria-label={`Operator ${i + 1}`} value={x.op} onChange={(e) => setFilters(filters.map((y, j) => (j === i ? { ...y, op: e.target.value } : y)))}>
                        {OPS.map((o) => <option key={o} value={o}>{o}</option>)}
                      </select>
                      {x.op !== "is_null" && x.op !== "not_null" && (
                        <input aria-label={`Value ${i + 1}`} value={x.value} onChange={(e) => setFilters(filters.map((y, j) => (j === i ? { ...y, value: e.target.value } : y)))} />
                      )}
                      <button type="button" className="und-link" onClick={() => setFilters(filters.filter((_, j) => j !== i))}>{t.removeCondition}</button>
                    </div>
                  ))}
                  <button type="button" className="und-link" onClick={() => setFilters([...filters, { column: "", op: "=", value: "" }])}>{t.addCondition}</button>
                </fieldset>
              </>
            )}
            <Field id="und-synonyms" label={t.alsoCalled} wide><input id="und-synonyms" value={v("synonyms")} onChange={on("synonyms")} /></Field>
          </>
        )}

        {k === "kpi" && (
          <>
            <Field id="und-metric" label={t.metric}>
              <select id="und-metric" value={v("metric")} onChange={on("metric")}>
                <option value="" />
                {metrics.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </Field>
            <Field id="und-target" label={t.target}><input id="und-target" type="number" value={v("target")} onChange={on("target")} /></Field>
            <Field id="und-direction" label={t.direction}>
              <select id="und-direction" value={v("direction") || "up"} onChange={on("direction")}>
                <option value="up">{t.up}</option>
                <option value="down">{t.down}</option>
              </select>
            </Field>
            <Field id="und-period" label={t.period}>
              <select id="und-period" value={v("period") || "month"} onChange={on("period")}>
                {PERIODS.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </Field>
          </>
        )}

        {k === "dimension" && (
          <>
            {datasetSelect()}
            {columnSelect()}
            <Field id="und-levels" label={t.levels} wide><input id="und-levels" value={v("levels")} onChange={on("levels")} /></Field>
          </>
        )}
        {k === "entity" && (
          <>
            {datasetSelect()}
            <Field id="und-key" label={t.keyColumns}><input id="und-key" value={v("key")} onChange={on("key")} /></Field>
          </>
        )}
        {k === "rule" && (
          <>
            {datasetSelect(true)}
            <Field id="und-check" label={t.checkType}><input id="und-check" value={v("checkType")} onChange={on("checkType")} placeholder="range" /></Field>
            <Field id="und-params" label={t.checkParams} wide>
              <input id="und-params" value={v("checkParams")} onChange={on("checkParams")} placeholder='{"column": "importe", "min": 0}' />
            </Field>
          </>
        )}
        {k === "synonym" && (
          <Field id="und-targets" label={t.targets} wide><input id="und-targets" value={v("targets")} onChange={on("targets")} /></Field>
        )}
        {k === "context" && (
          <Field id="und-entity" label={t.kindLabel.entity}><input id="und-entity" value={v("entity")} onChange={on("entity")} /></Field>
        )}
        {k === "column" && (
          <>
            {datasetSelect()}
            {columnSelect()}
            <Field id="und-classification" label={t.classification}>
              <select id="und-classification" value={v("classification")} onChange={on("classification")}>
                <option value="" />
                {["public", "internal", "sensitive", "pii"].map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </Field>
          </>
        )}
        <Field id="und-reason" label={t.reason} wide><input id="und-reason" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
      {error && <ul role="alert" className="und-list-plain und-error">{problemsOf(error).map((p) => <li key={p}>{p}</li>)}</ul>}
      <div className="und-actions model-tab__s2" >
        <span className="und-grow">
          {definition
            ? `${t.revisionLine(definition.current_revision, t.status[definition.current?.status ?? ""] ?? "", who(definition.current))} · ${definition.approved_revision ? t.officialIs(definition.approved_revision) : t.noOfficial}${k === "metric" ? ` · ${t.valueLater}` : ""}`
            : t.draftNote}
        </span>
        {definition && <button type="button" className="und-link" aria-expanded={history} onClick={() => setHistory(!history)}>{t.history}</button>}
        {definition && definition.state !== "deprecated" && (
          <PermittedButton permission="semantic.approve" onClick={() => retire.mutate(definition.id)}>{t.deprecate}</PermittedButton>
        )}
        <PermittedButton permission="semantic.write" variant="primary" type="submit" disabled={busy || (!definition && !name.trim())}>{t.save}</PermittedButton>
      </div>
      {history && full?.revisions && (
        <ol className="und-list-plain" aria-label={t.history}>
          {full.revisions.map((r) => (
            <li key={r.number}>
              {t.revisionLine(r.number, t.status[r.status] ?? r.status, who(r))}
              {r.reason ? ` — ${r.reason}` : ""}
              {r.decided_by ? ` · ${t.decidedBy(r.decided_by)}` : ""}
            </li>
          ))}
        </ol>
      )}
      {definition && <p className="und-muted">{t.draftNote}</p>}
    </form>
  );
}

export function ModelTab({ projectId, selected, onSelect }: { projectId: string; selected: string | null; onSelect: (id: string | null) => void }) {
  const { data } = useSemantic(projectId);
  const { data: dict } = useDictionary(projectId);
  const [creating, setCreating] = useState(false);
  const objects = data?.objects ?? [];
  const current = objects.find((o) => o.id === selected) ?? null;
  const columns = useMemo(() => {
    const out: Record<string, string[]> = {};
    for (const r of dict?.rows ?? []) (out[r.dataset] ??= []).push(r.column);
    return out;
  }, [dict]);
  const dates = useMemo(() => {
    const out: Record<string, string[]> = {};
    for (const r of dict?.rows ?? []) if (r.role === "date" || /date|time/i.test(r.type)) (out[r.dataset] ??= []).push(r.column);
    return out;
  }, [dict]);
  const metrics = objects.filter((o) => o.kind === "metric" && o.state !== "deprecated").map((o) => o.name);
  const ambiguous = Object.entries(data?.ambiguous_with_drafts ?? {}).filter(
    ([term, names]) => !current || names.includes(current.name) || term === current.name.toLowerCase(),
  );

  if (data && !objects.length && !creating)
    return (
      <EmptyState
        icon={IconMath}
        title={t.emptyModel}
        description={t.emptyModelHelp}
        action={
          <PermittedButton permission="semantic.write" variant="primary" onClick={() => setCreating(true)}>{t.newDefinition}</PermittedButton>
        }
      />
    );

  return (
    <div className="und-layout">
      <aside className="und-side" aria-label="Definitions">
        <PermittedButton permission="semantic.write" variant="primary" onClick={() => { setCreating(true); onSelect(null); }}>{t.newDefinition}</PermittedButton>
        {GROUPS.map((g) => {
          const items = objects.filter((o) => o.kind === g);
          if (!items.length) return null;
          return (
            <div key={g} className="model-tab__s3">
              <span className="und-label model-tab__s4" >{t.groups[g]}</span>
              {items.map((o) => (
                <button key={o.id} type="button" className={`und-item${o.id === selected ? " is-active" : ""}`} aria-current={o.id === selected ? "true" : undefined}
                  onClick={() => { setCreating(false); onSelect(o.id); }}>
                  <span className="und-item__row"><span className="und-item__name">{o.name}</span><Chip status={definitionStatus(o)} /></span>
                </button>
              ))}
            </div>
          );
        })}
      </aside>
      <section className="und-main" aria-label={current?.name ?? t.newDefinition}>
        {ambiguous.map(([term, names]) => (
          <div key={term} role="note" className="und-banner">
            <strong>{t.ambiguous(term, names.join(" and "))}</strong> {t.ambiguousHint}
          </div>
        ))}
        {current || creating ? (
          <Editor
            key={current ? `${current.id}-${current.current_revision}` : "new"}
            projectId={projectId}
            definition={current}
            kind={current?.kind ?? "metric"}
            columns={columns}
            dates={dates}
            metrics={metrics}
            onSaved={(d) => { setCreating(false); onSelect(d.id); }}
          />
        ) : (
          <p className="und-muted">{t.pickOne}</p>
        )}
      </section>
    </div>
  );
}
