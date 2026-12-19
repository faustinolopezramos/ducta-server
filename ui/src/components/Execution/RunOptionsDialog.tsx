import { useState } from "react";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { FormDialog } from "../ui/FormDialog";
import { pipelineType } from "../../utils/pipelineType";

export interface RunOptions {
  scope: "pipeline" | "selected" | "from" | "until" | "stale";
  node: string | null;
  startDate?: string;
  endDate?: string;
  hyperparams?: Record<string, unknown>;
  sampleRows?: number;
  pauseAfter?: string;
  reuseUpstream?: boolean;
  dryRun: boolean;
}

const show = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value) ?? "");

/** *text* as the kind of value *was* is: a number stays a number, a list a list. */
function parseLike(was: unknown, text: string): unknown {
  const t = text.trim();
  if (t === show(was)) return was;
  if (typeof was === "string") return t;
  if (t === "") return undefined;
  if (typeof was === "number") {
    const n = Number(t);
    return Number.isFinite(n) ? n : new Error("A number");
  }
  try {
    return JSON.parse(t);
  } catch {
    return new Error(typeof was === "boolean" ? "true or false" : "A JSON value");
  }
}

/** The hyperparameters a pipeline's ML nodes declare, together. */
export function mergedHyperparams(nodes?: Record<string, { hyperparams?: Record<string, unknown> }>): Record<string, unknown> {
  return Object.assign({}, ...Object.values(nodes ?? {}).map((n) => n.hyperparams ?? {}));
}

const SCOPES: { id: RunOptions["scope"]; label: string; needsNode?: boolean }[] = [
  { id: "pipeline", label: "The whole pipeline" },
  { id: "stale", label: "Only what changed since the last good run" },
  { id: "selected", label: "Only one node", needsNode: true },
  { id: "from", label: "From a node, and everything after it", needsNode: true },
  { id: "until", label: "Up to a node, and everything before it", needsNode: true },
];

/**
 * A run, said in full before it starts: what part of the pipeline, over which
 * dates, with which parameters, on a sample or for real, pausing where.
 */
export function RunOptionsDialog({
  pipeline,
  env,
  nodes,
  initialNode,
  type,
  requiresDates = true,
  hyperparams: declared = {},
  upstream = [],
  onRun,
  onCancel,
}: {
  pipeline: string;
  env: string;
  nodes: string[];
  initialNode?: string | null;
  /** batch, streaming, ml or hybrid: what there is to choose depends on it. */
  type?: string;
  /** False for a pipeline that takes no dates (`requires_dates: false`). */
  requiresDates?: boolean;
  /** The pipeline's hyperparameters with their current values (ML only). */
  hyperparams?: Record<string, unknown>;
  /** The pipelines a run of this one runs first. */
  upstream?: string[];
  onRun: (options: RunOptions) => void;
  onCancel: () => void;
}) {
  const [scope, setScope] = useState<RunOptions["scope"]>("pipeline");
  const [node, setNode] = useState<string>(initialNode ?? nodes[0] ?? "");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [params, setParams] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [reuse, setReuse] = useState(false);
  const kind = pipelineType(type);
  const [sample, setSample] = useState("");
  const [pauseAfter, setPauseAfter] = useState("");
  const [dryRun, setDryRun] = useState(false);

  let paramsError: string | null = null;
  let hyperparams: Record<string, unknown> | undefined;
  if (params.trim()) {
    try {
      const v = JSON.parse(params);
      if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error();
      hyperparams = v;
    } catch {
      paramsError = 'A JSON object, e.g. {"threshold": 0.8}';
    }
  }
  // A field left as it was is not sent: the run keeps the declared value.
  const badFields: Record<string, string> = {};
  for (const [name, text] of Object.entries(values)) {
    const parsed = parseLike(declared[name], text);
    if (parsed === undefined) continue;
    if (parsed instanceof Error) badFields[name] = parsed.message;
    else if (parsed !== declared[name]) hyperparams = { [name]: parsed, ...hyperparams };
  }
  const sampleRows = sample.trim() ? Number(sample) : undefined;
  const sampleError = sampleRows !== undefined && (!Number.isInteger(sampleRows) || sampleRows < 1) ? "A whole number of rows" : null;
  const dateError = startDate && endDate && startDate > endDate ? "The start is after the end" : null;
  const needsNode = SCOPES.find((s) => s.id === scope)?.needsNode;
  const ok = !paramsError && Object.keys(badFields).length === 0 && !sampleError && !dateError && (!needsNode || !!node);

  const submit = () =>
    ok &&
    onRun({
      scope,
      node: needsNode ? node : null,
      startDate: startDate || undefined,
      endDate: endDate || undefined,
      hyperparams,
      sampleRows,
      pauseAfter: pauseAfter || undefined,
      ...(reuse ? { reuseUpstream: true } : {}),
      dryRun,
    });

  return (
    <FormDialog label={`Run ${pipeline} with options`} className="run-options" onClose={onCancel}>
      <div className="add-node-title">Run {pipeline} in {env}</div>
      <div className="add-node-fields">
        {kind === "hybrid" && (
          <p className="run-options__note">
            Runs in two phases: the batch nodes run to the end, then the streams start and read what they wrote.
          </p>
        )}
        {upstream.length > 0 && scope === "pipeline" && (
          <label className="run-options__check">
            <input type="checkbox" checked={reuse} onChange={(e) => setReuse(e.target.checked)} />
            <span>Reuse upstream if up to date <small>({upstream.join(", ")})</small></span>
          </label>
        )}
        <Field label="What to run">
          <select className="mono-input" value={scope} onChange={(e) => setScope(e.target.value as RunOptions["scope"])}>
            {SCOPES.map((s) => (
              <option key={s.id} value={s.id}>{s.label}</option>
            ))}
          </select>
        </Field>
        {needsNode && (
          <Field label="Node">
            <select className="mono-input" value={node} onChange={(e) => setNode(e.target.value)}>
              {nodes.map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </Field>
        )}
        {requiresDates && <div className="run-options__row">
          <Field label="From date" error={dateError ?? undefined}>
            <input className="mono-input" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </Field>
          <Field label="To date">
            <input className="mono-input" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </Field>
        </div>}
        {kind === "ml" && Object.keys(declared).length > 0 && (
          <fieldset className="run-options__params">
            <legend>Hyperparameters for this run</legend>
            {Object.entries(declared).map(([name, value]) => (
              <Field key={name} label={name} error={badFields[name]}>
                <input
                  className="mono-input"
                  value={values[name] ?? show(value)}
                  onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))}
                />
              </Field>
            ))}
          </fieldset>
        )}
        {kind === "ml" && (
          <details className="run-options__advanced" open={Object.keys(declared).length === 0 || undefined}>
            <summary>As JSON</summary>
            <Field label="Parameters" help="Any hyperparameter, declared or not; it wins over the fields above" error={paramsError ?? undefined}>
              <input className="mono-input" value={params} onChange={(e) => setParams(e.target.value)} placeholder='{"threshold": 0.8}' />
            </Field>
          </details>
        )}
        <div className="run-options__row">
          <Field label="Sample rows" help="Read only this many rows of each input; write to scratch" error={sampleError ?? undefined}>
            <input className="mono-input" inputMode="numeric" value={sample} onChange={(e) => setSample(e.target.value)} placeholder="all" />
          </Field>
          <Field label="Pause after" help="A data breakpoint">
            <select className="mono-input" value={pauseAfter} onChange={(e) => setPauseAfter(e.target.value)}>
              <option value="">—</option>
              {nodes.map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </Field>
        </div>
        <label className="run-options__check">
          <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} /> Dry run: plan it, write nothing
        </label>
      </div>
      <div className="add-node-actions">
        <Button variant="ghost" size="sm" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" size="sm" onClick={submit} disabled={!ok}>Run in {env}</Button>
      </div>
    </FormDialog>
  );
}
