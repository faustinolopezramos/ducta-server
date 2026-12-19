import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { IconAlertTriangle } from "@tabler/icons-react";
import { useAIDrafts, useAISettings, type AIJobRequest } from "../../../api/aiApi";
import { useEnvironments } from "../../../api/queries";
import { usePermission } from "../../../hooks/usePermission";
import { routes } from "../../../utils/routes";
import { Button } from "../../ui/Button";
import { gapsSentence } from "../aiText";
import { mlRequest } from "./mlRequest";
import type { AIDraftMode } from "./types";

const PROMPT_STARTERS: Record<AIDraftMode["kind"], string[]> = {
  new: [
    "Latest row per key, duplicates dropped",
    "Daily totals per store",
    "Join with a lookup, unknown → 'other'",
    "Only rows inside the run's dates",
  ],
  extend: [
    "Aggregate latest per customer",
    "Calculate rolling 7-day average",
    "Filter outliers and log statistics",
  ],
  quality: [
    "Primary key uniqueness & not null",
    "Numeric ranges and thresholds",
    "Categorical allowed values set",
  ],
  docs: [
    "Document column business definitions",
    "Identify PII and sensitive data",
    "Document transformation logic",
  ],
  fix: [
    "Handle missing or null values gracefully",
    "Fix data type conversion mismatch",
    "Add fallback for empty partitions",
  ],
  intent: [],
};

const ML_STARTERS = [
  "Split by date, not at random",
  "Keep the features easy to explain",
  "Missing a positive case costs more than a false alarm",
];

export function DescribeStep({
  projectId,
  mode,
  pending,
  error,
  onSubmit,
  onCancel,
  onShowDrafts,
}: {
  projectId: string;
  mode: AIDraftMode;
  pending: boolean;
  error: string | null;
  onSubmit: (body: AIJobRequest) => void;
  onCancel: () => void;
  onShowDrafts: () => void;
}) {
  const [text, setText] = useState(
    mode.kind === "fix"
      ? (mode.note ?? "")
      : mode.kind === "extend" || mode.kind === "new"
        ? (mode.request ?? "")
        : "",
  );
  const { data: settings, isLoading } = useAISettings();
  const { data: drafts } = useAIDrafts(projectId);
  const ready = Boolean(settings?.configured && settings.model);
  const isFix = mode.kind === "fix";
  // A note is optional for everything but a new pipeline and new nodes.
  const optional = mode.kind !== "new" && mode.kind !== "extend";
  const [env, setEnv] = useState(mode.kind === "quality" || mode.kind === "intent" ? mode.env : "");
  // A new pipeline, or several designed first (Ducta Architect).
  const [scale, setScale] = useState<"one" | "several">(mode.kind === "new" ? (mode.scale ?? "one") : "one");
  const several = mode.kind === "new" && scale === "several";
  const trains = mode.kind === "new" && several && Boolean(mode.trains);
  const { data: envData } = useEnvironments(projectId);
  const declared: string[] = envData?.environments ?? [];
  const envs = declared.length ? declared : env ? [env] : [];
  const canSubmit = ready && !pending && (optional || text.trim().length > 0);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    const note = text.trim() || undefined;
    onSubmit(
      mode.kind === "fix"
        ? { kind: "fix", pipeline: mode.pipeline, note, execution_id: mode.executionId }
        : mode.kind === "extend"
          ? { kind: "extend", pipeline: mode.pipeline, request: text.trim() }
        : mode.kind === "quality"
          ? { kind: "quality", pipeline: mode.pipeline, node: mode.node, env, note }
          : mode.kind === "docs"
            ? { kind: "docs", note }
            : mode.kind === "intent"
              ? { kind: "intent_compile", intent: mode.intent, env, note }
            : several
              ? { kind: "architect_plan", request: trains ? mlRequest(text) : text.trim() }
              : { kind: "new", request: text.trim() },
    );
  };

  return (
    <form className="ai-step" onSubmit={submit} noValidate>
      {isFix && (
        <p className="ai-context">
          {mode.executionId
            ? "The error this run failed with is sent along, with the pipeline's file and the code its nodes run."
            : mode.problems
              ? `${mode.problems === 1 ? "The problem the validator reports is" : `The ${mode.problems} problems the validator reports are`} sent along, with the pipeline's file and the code its nodes run.`
              : "The pipeline's file and the code its nodes run are sent along."}
        </p>
      )}
      {mode.kind === "extend" && (
        <>
          <p className="ai-context">
            The model reads this pipeline (its file, the code its nodes run and the catalog) and continues it.
          </p>
          {mode.nodes && mode.nodes.length > 0 && (
            <ul className="ai-node-chips" aria-label="Its nodes">
              {mode.nodes.map((n) => (
                <li key={n.name}>
                  {n.name}
                  {n.outputs.length ? ` → ${n.outputs.join(", ")}` : ""}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {mode.kind === "quality" && (
        <div className="ai-context ai-env">
          <label htmlFor="ai-env">Measured in</label>
          <select id="ai-env" className="projects-modal__input" value={env} onChange={(e) => setEnv(e.target.value)}>
            {envs.map((e) => (
              <option key={e} value={e}>
                {e}
              </option>
            ))}
          </select>
          <span className="ai-dim">column statistics only, never rows</span>
        </div>
      )}
      {mode.kind === "intent" && (
        <>
          <p className="ai-context">
            The model reads the intent and writes its function. Ducta writes the pipeline itself and proves every
            attempt against the examples, the types and the rules, with no model. Nothing is written until you apply.
          </p>
          <div className="ai-context ai-env">
            <label htmlFor="ai-env">Sample from</label>
            <select id="ai-env" className="projects-modal__input" value={env} onChange={(e) => setEnv(e.target.value)}>
              {envs.map((e) => (
                <option key={e} value={e}>
                  {e}
                </option>
              ))}
            </select>
            <span className="ai-dim">the rules run on it here; its rows never reach the model</span>
          </div>
        </>
      )}
      {mode.kind === "docs" && (
        <p className="ai-context">
          {mode.gaps ? `${gapsSentence(mode.gaps)} ` : ""}It adds one line to each, and lists the columns that hold
          personal data (metadata.pii). Nothing else in the files changes.
        </p>
      )}
      {mode.kind === "new" && (
        <fieldset className="ai-scale">
          <legend>What to build</legend>
          <label htmlFor="ai-scale-one" className={`ai-scale__option${scale === "one" ? " is-selected" : ""}`}>
            <input id="ai-scale-one" type="radio" name="ai-scale" checked={scale === "one"} onChange={() => setScale("one")} />
            <b>New result wanted</b>
            <span className="ai-dim">
              The model drafts what one dataset must be, with examples. You check the examples, then compile it.
            </span>
          </label>
          <label htmlFor="ai-scale-several" className={`ai-scale__option${scale === "several" ? " is-selected" : ""}`}>
            <input
              id="ai-scale-several"
              type="radio"
              name="ai-scale"
              checked={scale === "several"}
              onChange={() => setScale("several")}
            />
            <b>Architect: several pipelines, design first</b>
            <span className="ai-dim">
              Ducta Architect drafts a blueprint (datasets, pipelines, contracts). You approve it, then it is built.
            </span>
          </label>
        </fieldset>
      )}
      <label className="projects-modal__label" htmlFor="ai-request">
        {optional
          ? "Anything the model should know? (optional)"
          : mode.kind === "extend"
            ? "What should the new nodes do?"
            : mode.kind === "new" && !several
              ? "Describe the dataset"
              : trains
                ? "What should the model predict, and from what data?"
                : "Describe it"}
      </label>
      <textarea
        id="ai-request"
        className="projects-modal__input ai-textarea"
        rows={4}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={
          isFix
            ? "Tuition comes in cents"
            : mode.kind === "extend"
              ? "After clean_orders, a node that keeps one row per customer (latest order wins)"
            : mode.kind === "quality"
              ? "order_id is the key"
              : mode.kind === "docs"
                ? "Write the descriptions in Spanish"
                : trains
                  ? "Which customers will not buy again next quarter, from their orders"
                : several
                  ? "Revenue per store and day, and orders per day, from the cleaned silver orders"
                  : "Paid amount per store; cancelled orders do not count"
        }
        // eslint-disable-next-line jsx-a11y/no-autofocus -- the dialog's one field
        autoFocus
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(e);
        }}
      />
      <div className="ai-starters" role="region" aria-label="Suggested prompt starters">
        <span className="ai-starters__label">Quick ideas:</span>
        <div className="ai-starters__chips">
          {(trains ? ML_STARTERS : PROMPT_STARTERS[mode.kind]).map((starter) => (
            <button
              key={starter}
              type="button"
              className="ai-starter-chip"
              onClick={() => {
                setText((prev) => {
                  const trimmed = prev.trim();
                  if (!trimmed) return starter;
                  return `${trimmed}\n- ${starter}`;
                });
              }}
            >
              + {starter}
            </button>
          ))}
        </div>
      </div>
      {mode.kind !== "docs" && (
        <p className="projects-modal__hint">
          {isFix
            ? "It may change this pipeline's file and its modules, nothing else."
            : mode.kind === "extend"
              ? "It may add nodes, functions and datasets to this pipeline. Existing nodes and functions stay as they are. Ducta checks the draft before you see it."
            : mode.kind === "quality"
              ? "It may change this node's quality block, nothing else. The checks are run on the data before you see them."
              : several
                ? "It may add pipelines, new modules and new datasets. Existing files are never changed."
                : "It may add one pipeline, new modules and new datasets. Existing files are never changed."}
        </p>
      )}

      <ModelLine loading={isLoading} />

      {error && (
        <p className="dash-form-error" role="alert">
          {error}
        </p>
      )}
      <div className="ai-actions">
        {drafts && drafts.length > 0 && (
          <button type="button" className="ai-link ai-actions__start" onClick={onShowDrafts}>
            Drafts ({drafts.length})
          </button>
        )}
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" loading={pending} disabled={!canSubmit}>
          {several ? "Design" : SUBMIT[mode.kind]}
        </Button>
      </div>
    </form>
  );
}

const SUBMIT: Record<AIDraftMode["kind"], string> = {
  new: "Generate draft",
  fix: "Draft a fix",
  extend: "Draft the nodes",
  quality: "Propose checks",
  docs: "Propose descriptions",
  intent: "Compile",
};

/** Which model will answer, and whether anything leaves this machine. */
function ModelLine({ loading }: { loading: boolean }) {
  const { data: s } = useAISettings();
  const canConfigure = usePermission("ai.configure");
  const settingsLink = routes.serverSettings("ai");
  if (loading || !s) return <div className="ai-model ai-model--muted">Checking the AI model…</div>;
  if (!s.configured || !s.model) {
    return (
      <div className="ai-model ai-model--warn" role="status">
        <IconAlertTriangle size={14} aria-hidden="true" />
        <span>No AI model is set up on this server yet.</span>
        {canConfigure ? (
          <Link className="ai-link" to={settingsLink}>
            Set one up
          </Link>
        ) : (
          <span className="ai-dim">Ask an admin to set one up.</span>
        )}
      </div>
    );
  }
  const host = s.endpoint ? s.endpoint.replace(/^https?:\/\//, "").replace(/\/.*$/, "") : "";
  return (
    <div className="ai-model">
      <span className={`ai-dot ${s.is_local ? "ai-dot--ok" : "ai-dot--remote"}`} aria-hidden="true" />
      <span className="ai-model__text">
        <b>{s.model}</b> · {(s.label ?? "").replace(/ \((local|Claude)\)$/, "")}
        {s.is_local ? ", local: nothing leaves this machine" : `: sends project configuration and code to ${host}`}
      </span>
      <Link className="ai-link ai-model__change" to={settingsLink}>
        Change
      </Link>
    </div>
  );
}

// ── 2. Progress ──────────────────────────────────────────────────────────────

