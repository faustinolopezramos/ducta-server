import { useState } from "react";
import { Link } from "react-router-dom";
import type { Answer } from "../../api/analystApi";
import { analystText as t } from "../../i18n/analyst.en";
import { routes } from "../../utils/routes";
import { ago } from "../Understand/bits";
import { AnswerChart, formatValue, ResultTable } from "./Chart";

function Chips({ answer }: { answer: Answer }) {
  const chips: [string, string][] = [];
  if (answer.period) chips.push([t.chip.period, answer.period.label]);
  if (answer.previous_period) chips.push([t.chip.comparedWith, answer.previous_period.label]);
  for (const m of answer.metrics ?? []) chips.push([t.chip.metric, m.unit ? `${m.name} (${m.unit})` : m.name]);
  if (answer.dimensions?.length) chips.push([t.chip.by, answer.dimensions.join(", ")]);
  for (const f of answer.filters ?? []) chips.push([t.chip.filter, f]);
  const limit = answer.plan?.limit;
  if (answer.plan?.intent === "ranking" && typeof limit === "number") chips.push([t.chip.top, String(limit)]);
  return (
    <ul className="ask-chips" aria-label="What was used">
      {chips.map(([label, value]) => <li key={`${label}${value}`}><b>{label}</b> {value}</li>)}
    </ul>
  );
}

function Calculation({ answer }: { answer: Answer }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard?.writeText(answer.query?.sql ?? "").then(() => setCopied(true), () => undefined);
  };
  return (
    <details className="ask-calc">
      <summary>{t.howCalculated}</summary>
      <div className="ask-calc__body">
        <ul className="ask-explain">{(answer.explanation ?? []).map((line) => <li key={line}>{line}</li>)}</ul>
        {!!answer.sources?.length && (
          <p className="ask-dim">
            {t.sources}: {answer.sources.map((s) => `${s.dataset}${s.profiled_at ? `, ${t.profiled(ago(s.profiled_at))}` : ""}`).join(" · ")}
          </p>
        )}
        {answer.query && (
          <>
            <div className="ask-row">
              <span className="ask-dim">{t.queryRan}</span>
              <button type="button" className="ask-small" onClick={copy}>{copied ? t.copied : t.copySql}</button>
            </div>
            <pre className="ask-sql">{answer.query.sql}</pre>
            <ul className="ask-checks" aria-label="Checks the query passed">
              {answer.query.checks.map((c) => <li key={c}>{c}</li>)}
            </ul>
          </>
        )}
        <p className="ask-dim">{t.footer(answer.model, answer.provider, ((answer.duration_ms ?? 0) / 1000).toFixed(2))}</p>
      </div>
    </details>
  );
}

function Answered({ answer }: { answer: Answer }) {
  const result = answer.result!;
  // A comparison reads best as its table, with the change in %; its chart is one click away.
  const compared = result.columns.some((c) => c.role === "change");
  const [view, setView] = useState<"chart" | "table">(answer.chart && !compared ? "chart" : "table");
  return (
    <>
      {answer.summary && (
        <div className="ask-summary">
          <p>{answer.summary}</p>
          <small>{t.byModel}</small>
        </div>
      )}
      <Chips answer={answer} />
      {!!answer.warnings?.length && (
        <ul className="ask-warnings">{answer.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      )}
      {result.rows.length === 1 && result.columns.length === 1 ? (
        <p className="ask-figure">
          {formatValue(result.rows[0][0], result.columns[0])}
          {result.columns[0].unit && <small> {result.columns[0].unit}</small>}
        </p>
      ) : result.rows.length > 0 && (
        <>
          {answer.chart && (
            <div role="group" aria-label={t.view} className="ask-toggle">
              <button type="button" aria-pressed={view === "chart"} onClick={() => setView("chart")}>{t.chart}</button>
              <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>{t.table}</button>
            </div>
          )}
          {view === "chart" && answer.chart
            ? <AnswerChart chart={answer.chart} columns={result.columns} rows={result.rows} />
            : <ResultTable columns={result.columns} rows={result.rows} />}
        </>
      )}
      <Calculation answer={answer} />
    </>
  );
}

const BADGE: Record<string, string> = { refused: t.refused, forbidden: t.forbidden, too_slow: t.tooSlow, error: t.failed };

/** One answer: a result with its calculation, a question back, or why there is none. */
export function AnswerCard({ answer, projectId, onChoose }: {
  answer: Answer;
  projectId: string;
  onChoose: (option: string) => void;
}) {
  if (answer.status === "answered") {
    return <article aria-label="Answer" className="ask-card"><Answered answer={answer} /></article>;
  }
  if (answer.status === "clarify" && answer.clarify) {
    return (
      <article aria-label="Question back" className="ask-card is-warn">
        <div className="ask-row is-start"><span className="ask-badge is-warn">{t.whichOne}</span><strong>{answer.clarify.question}</strong></div>
        <p className="ask-dim">{t.whichOneHint}</p>
        <div className="ask-options">
          {answer.clarify.options.map((o) => <button key={o} type="button" className="ask-option" onClick={() => onChoose(o)}>{o}</button>)}
        </div>
      </article>
    );
  }
  if (answer.status === "unsupported") {
    return (
      <article aria-label="Not defined" className="ask-card">
        <div className="ask-row is-start"><span className="ask-badge">{t.notDefined}</span></div>
        <p>{answer.reason ?? answer.error}</p>
        {answer.reason && <small className="ask-dim">{t.modelReason}</small>}
        {!!answer.suggestions?.length && <small className="ask-dim">{t.closeNames(answer.suggestions.join(", "))}</small>}
        <Link className="ask-linkbutton" to={routes.data(projectId, "metrics")}>{t.defineMetric}</Link>
      </article>
    );
  }
  return (
    <article aria-label="Not answered" className="ask-card is-error">
      <div className="ask-row is-start"><span className="ask-badge is-error">{BADGE[answer.status] ?? t.failed}</span></div>
      <p>{answer.error ?? answer.reason}</p>
    </article>
  );
}
