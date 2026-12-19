/**
 * BUILD — Builder mode's guided journey: the person says the result they
 * want; DUCTA's agents explore, propose and run; the person decides at each
 * gate. Steps are reviewed as cards in business language with sample rows before and
 * after, never as code.
 */
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { PageContainer, PageHeader } from "../../components/ui";
import { Button } from "../../components/ui/Button";
import { PermittedButton } from "../../components/ui/PermittedButton";
import { apiErrorMessage } from "../../api/mutations/errors";
import {
  useAdvanceGoal,
  useDecideGate,
  useGoal,
  useGoals,
  useStagePreview,
  useStartGoal,
  useStopGoal,
  useTryGoal,
  type GoalArtifact,
  type GoalStatus,
} from "../../api/goalsApi";
import { useAsk, useCreateConversation } from "../../api/analystApi";
import { useAISettings } from "../../api/aiApi";
import { useProjectDatasets } from "../../api/queries/datasets";
import { IntentSummary, readIntent } from "../../components/AI/IntentDraftSummary";
import { routes } from "../../utils/routes";
import { formatRelative } from "../../utils/timeLabels";
import { builderText as t } from "../../i18n/builder.en";
import { OtherStarts } from "./OtherStarts";
import "./builder.css";

const STEP_OF_STATE: Record<string, number> = {
  new: 0, explored: 1, intent_drafted: 2, intent_accepted: 2, designed: 3, configured: 3,
  reviewed: 4, approved: 5, ran: 5, run_failed: 5, diagnosed: 3, validated: 6,
  validation_failed: 3, done: 7, stopped: 0,
};

const stateOf = (state: string) => t.state[state] ?? state;

function latest(artifacts: GoalArtifact[], kind: string): GoalArtifact | undefined {
  return [...artifacts].reverse().find((a) => a.kind === kind);
}

/** States that send the goal back to an earlier step: the journey says why it moved back. */
const BACK: Record<string, string> = {
  diagnosed: "The run failed: the agents revise the design.",
  validation_failed: "The written results did not hold: the agents revise the design.",
};

function Journey({ state }: { state: string }) {
  const at = STEP_OF_STATE[state] ?? 0;
  return (
    <>
    {BACK[state] && <p role="status" className="bld-notice">{BACK[state]}</p>}
    <ol className="bld-journey" aria-label="Journey">
      {t.journey.map((label, i) => (
        <li key={label} className={i < at ? "is-done" : i === at ? "is-now" : undefined} aria-current={i === at ? "step" : undefined}>
          {label}
        </li>
      ))}
    </ol>
    </>
  );
}

function Table({ columns, rows }: { columns: string[]; rows: Record<string, unknown>[] }) {
  return (
    <div className="bld-table-wrap">
      <table className="bld-table">
        <thead>
          <tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{columns.map((c) => <td key={c}>{r[c] == null ? "—" : String(r[c])}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One node of the design: its steps as sentences, each with sample rows after it. */
function StageCard({ projectId, name, node, card, quality, env }: {
  projectId: string; name: string; node: any; card: any; quality: any; env: string;
}) {
  const preview = useStagePreview(projectId, node?.inputs ?? null, node?.steps ?? [], env);
  const checks = Object.keys(quality?.checks ?? {});
  return (
    <section className="bld-card" aria-labelledby={`stage-${name}`}>
      <h4 id={`stage-${name}`} className="bld-h4">{card?.description || name}</h4>
      <p className="bld-muted">{Object.values(node?.inputs ?? {}).join(", ")} → {(node?.outputs ?? []).join(", ")}</p>
      {preview.data && (
        <details>
          <summary>{t.sampleBefore(preview.data.input.name)}</summary>
          <Table columns={preview.data.input.columns} rows={preview.data.input.rows} />
        </details>
      )}
      <ol className="bld-steps">
        {(card?.sentences ?? []).map((s: string, i: number) => {
          const step = preview.data?.steps[i];
          return (
            <li key={i}>
              <span>{s}</span>
              {step?.error && <p role="alert" className="bld-error">{step.error}</p>}
              {step?.columns && (
                <details>
                  <summary className="bld-muted">{t.rows(step.total)}</summary>
                  <Table columns={step.columns} rows={step.rows ?? []} />
                </details>
              )}
            </li>
          );
        })}
      </ol>
      {preview.isError && <p role="alert" className="bld-error">{apiErrorMessage(preview.error)}</p>}
      {checks.length > 0 && <p className="bld-muted">{t.checksTitle}: {checks.join(", ")}</p>}
    </section>
  );
}

function AskBox({ projectId, env }: { projectId: string; env: string }) {
  const [question, setQuestion] = useState("");
  const create = useCreateConversation(projectId);
  const ask = useAsk(projectId);
  const [answer, setAnswer] = useState<string | null>(null);
  // One conversation for the goal's questions, not one per question in Analysis › Ask.
  const [conversationId, setConversationId] = useState<string | null>(null);
  const submit = async () => {
    let id = conversationId;
    if (!id) {
      id = (await create.mutateAsync(undefined)).id;
      setConversationId(id);
    }
    const message = await ask.mutateAsync({ conversationId: id, question, env });
    setAnswer(message.answer.summary ?? message.answer.reason ?? message.answer.error ?? message.status);
  };
  return (
    <form className="bld-ask" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      <label className="bld-label">
        {t.ask}
        <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t.askPlaceholder} />
      </label>
      <Button type="submit" variant="secondary" loading={create.isPending || ask.isPending} disabled={!question.trim()}>
        {t.ask}
      </Button>
      {answer && <p className="bld-answer">{answer}</p>}
      {(create.isError || ask.isError) && <p role="alert" className="bld-error">{apiErrorMessage(create.error ?? ask.error)}</p>}
    </form>
  );
}

/** At the first gate: the result wanted on the project's own rows, to decide on figures. */
function TryReal({ projectId, goalId }: { projectId: string; goalId: string }) {
  const attempt = useTryGoal(projectId);
  const data = attempt.data;
  return (
    <div className="bld-try">
      <div className="bld-actions bld-try__ask">
        <Button variant="secondary" loading={attempt.isPending} onClick={() => attempt.mutate(goalId)}>{t.tryReal}</Button>
        <span className="bld-muted">{t.tryHint}</span>
      </div>
      {attempt.isError && <p role="alert" className="bld-error">{apiErrorMessage(attempt.error)}</p>}
      {data && !data.ok && <p role="status" className="bld-muted">{data.reason}</p>}
      {data?.ok && (
        <section className="bld-try__result" aria-labelledby="bld-try">
          <h4 id="bld-try" className="bld-h4">
            {t.tryTitle} <span className="bld-muted">{t.tryShown(data.rows?.length ?? 0, data.total ?? 0)}</span>
          </h4>
          {data.total ? <Table columns={data.columns ?? []} rows={data.rows ?? []} /> : <p className="bld-muted">{t.tryNone}</p>}
          {data.sampled && <p className="bld-muted">{t.trySampled(data.sources ?? [])}</p>}
          <Notes title={t.tryConcerns} items={data.concerns} />
          <Notes title={t.assumptions} items={data.assumptions} />
          <details>
            <summary className="bld-muted">{t.tryHow}</summary>
            <ol className="bld-steps">{(data.steps ?? []).map((s) => <li key={s}>{s}</li>)}</ol>
          </details>
        </section>
      )}
    </div>
  );
}

function Notes({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null;
  return (
    <div className="bld-notes">
      <strong>{title}</strong>
      <ul className="bld-list">{items.map((i) => <li key={i}>{i}</li>)}</ul>
    </div>
  );
}

function Gate({ projectId, status }: { projectId: string; status: GoalStatus }) {
  const decide = useDecideGate(projectId);
  const advance = useAdvanceGoal(projectId);
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const gate = status.waiting_for!;
  // A decision is the go-ahead: the agents take the next step without a second click
  // (approved: the next move; sent back: the step again, with the note).
  const go = (decision: "approved" | "rejected") =>
    decide.mutate(
      { goalId: status.goal.id, gate: gate.gate, decision, note },
      {
        onSuccess: (data: { goal?: { state?: string } }) => {
          const state = data?.goal?.state;
          if (state && state !== "done" && state !== "stopped") advance.mutate(status.goal.id);
        },
      },
    );
  return (
    <section className="bld-gate" aria-labelledby="bld-gate">
      <h2 id="bld-gate" className="bld-h3">{t.waiting(gate.question)}</h2>
      {gate.gate === "intent_accepted" && <TryReal projectId={projectId} goalId={status.goal.id} />}
      {gate.gate === "design_approved" && (
        <Notes title={t.assumptions} items={latest(status.artifacts, "blueprint")?.body?.blueprint?.assumptions} />
      )}
      <div className="bld-actions">
        <PermittedButton permission={gate.permission} variant="primary" loading={decide.isPending} onClick={() => go("approved")}>
          {t.approve}
        </PermittedButton>
        <PermittedButton permission={gate.permission} variant="secondary" onClick={() => setRejecting(true)}>
          {t.reject}
        </PermittedButton>
      </div>
      {rejecting && (
        <div className="bld-reject">
          <label className="bld-label">
            {t.rejectNote}
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} />
          </label>
          <Button variant="secondary" disabled={!note.trim()} onClick={() => go("rejected")}>{t.sendBack}</Button>
          {!note.trim() && <p className="bld-muted">{t.noteRequired}</p>}
        </div>
      )}
      {decide.isError && <p role="alert" className="bld-error">{apiErrorMessage(decide.error)}</p>}
    </section>
  );
}

type Facts = Record<string, { rows?: number | null; columns?: { name: string }[] }>;

/**
 * What the agents read, folded: a table's 31 columns are evidence, not the decision. What
 * the project's own pipelines write (intermediate tables, a model's metrics) stands apart,
 * unless this result reads it.
 */
function Sources({ projectId, datasets, reads }: { projectId: string; datasets: Facts; reads: Set<string> }) {
  const { data: catalog } = useProjectDatasets(projectId);
  const written = new Set((catalog?.datasets ?? []).filter((d) => d.producers.length > 0).map((d) => d.name));
  const all = Object.entries(datasets).sort(([a], [b]) => Number(reads.has(b)) - Number(reads.has(a)) || a.localeCompare(b));
  const sources = all.filter(([name]) => reads.has(name) || !written.has(name));
  const built = all.filter(([name]) => !reads.has(name) && written.has(name));
  const list = (entries: typeof all) => (
    <ul className="bld-sources">
      {entries.map(([name, d]) => (
        <li key={name}>
          <details>
            <summary>
              <strong>{name}</strong>{" "}
              <span className="bld-muted">
                {[t.rows(d.rows), t.columns(d.columns?.length ?? 0), reads.has(name) ? t.usedByResult : ""].filter(Boolean).join(" · ")}
              </span>
            </summary>
            <p className="bld-muted bld-sources__columns">{(d.columns ?? []).map((c) => c.name).join(", ")}</p>
          </details>
        </li>
      ))}
    </ul>
  );
  return (
    <section className="bld-card" aria-labelledby="bld-sources">
      <h2 id="bld-sources" className="bld-h3">{t.sources}</h2>
      {list(sources)}
      {built.length > 0 && (
        <details className="bld-built" open={sources.length === 0}>
          <summary>{t.built} ({built.length})</summary>
          <p className="bld-muted">{t.builtHelp}</p>
          {list(built)}
        </details>
      )}
    </section>
  );
}

function Timeline({ projectId, goalId }: { projectId: string; goalId: string }) {
  const { data, error } = useGoal(projectId, goalId);
  const advance = useAdvanceGoal(projectId);
  const stop = useStopGoal(projectId);
  if (error) return <p role="alert" className="bld-error">{apiErrorMessage(error)}</p>;
  if (!data) return null;
  const { goal } = data;
  const facts = latest(data.artifacts, "source_facts");
  const intent = latest(data.artifacts, "intent");
  const plan = latest(data.artifacts, "stage_plan");
  const review = latest(data.artifacts, "review");
  const validation = latest(data.artifacts, "validation_report");
  const nodes: Record<string, any> = Object.values(plan?.body?.pipelines ?? {}).reduce(
    (acc: Record<string, any>, p: any) => ({ ...acc, ...(p?.nodes ?? {}) }), {},
  );
  const certification = data.decisions.find((d) => d.gate === "certified" && d.decision === "approved");
  const needsData = goal.state === "new" && !data.running && data.tasks.at(-1)?.outcome === "needs_person";
  // The datasets the result is computed from: they lead the sources, by name.
  const reads = new Set(
    Object.entries(intent?.body.files ?? {}).flatMap(([path, text]) => readIntent(path, String(text))?.from ?? []),
  );
  const final = goal.state === "done" || goal.state === "stopped";
  const gate = data.waiting_for && !data.running ? data.waiting_for.gate : null;
  // Each gate goes under the artifact it decides on, when that artifact is shown.
  const gateUnder = (kind: string) => gate === kind ? <Gate projectId={projectId} status={data} /> : null;
  const gateBelow =
    (gate === "certified" && Boolean(validation)) ||
    (gate === "design_approved" && Boolean(review)) ||
    (gate === "intent_accepted" && Boolean(intent));
  return (
    <div className="bld-goal">
      <Journey state={goal.state} />
      <div className="bld-status">
        <strong>{t.state[goal.state] ?? goal.state}</strong>
        <span className="bld-muted bld-usage">{t.usage(goal.usage.tasks, goal.usage.model_calls)}</span>
      </div>
      {goal.note && <p className="bld-note">{goal.note}</p>}
      {needsData && (
        <p role="status" className="bld-notice">
          {t.needsData} <Link to={routes.data(projectId, "sources", { add: "new" })}>{t.addData}</Link>
        </p>
      )}
      {data.running && <p className="bld-working" role="status">{t.working(data.tasks.at(-1)?.outcome === "running" ? data.tasks.at(-1)?.move : undefined)}</p>}
      {/* The decision sits under what it decides on; up here, only where to find it. */}
      {gate && !gateBelow && <Gate projectId={projectId} status={data} />}
      {gate && gateBelow && (
        <p role="status" className="bld-notice">
          {t.decisionBelow} <a href="#bld-gate">{t.toDecision}</a>
        </p>
      )}
      {!data.waiting_for && !data.running && !final && (
        <div className="bld-actions">
          <PermittedButton permission="ai.use" variant="primary" loading={advance.isPending} onClick={() => advance.mutate(goal.id)}>
            {t.continue}
          </PermittedButton>
          <PermittedButton permission="ai.use" variant="secondary" onClick={() => stop.mutate(goal.id)}>{t.stop}</PermittedButton>
        </div>
      )}
      {advance.isError && <p role="alert" className="bld-error">{apiErrorMessage(advance.error)}</p>}

      {certification && <p className="bld-certified">{t.certified(certification.person.username ?? "")}</p>}
      {validation && (
        <section className="bld-card" aria-labelledby="bld-validation">
          <h2 id="bld-validation" className="bld-h3">{t.validation}</h2>
          <ul className="bld-list">
            {(validation.body.checks ?? []).map((c: any, i: number) => (
              <li key={i} className={c.passed ? "is-ok" : "is-bad"}>{c.check}: {c.passed ? t.passed : t.failed} <span className="bld-muted">{c.detail}</span></li>
            ))}
          </ul>
          <AskBox projectId={projectId} env={goal.env} />
        </section>
      )}
      {validation && gateUnder("certified")}
      {review && (
        <section aria-labelledby="bld-design">
          <h2 id="bld-design" className="bld-h3">{t.design}</h2>
          {Object.entries(review.body.cards ?? {}).map(([name, card]) => (
            <StageCard key={name} projectId={projectId} name={name} node={nodes[name]} card={card}
                       quality={review.body.quality?.[name]} env={goal.env} />
          ))}
        </section>
      )}
      {review && gateUnder("design_approved")}
      {intent && (
        <section className="bld-card" aria-labelledby="bld-intent">
          <h2 id="bld-intent" className="bld-h3">{t.intent}</h2>
          <Notes title={t.corrections} items={intent.body.corrections} />
          {Object.entries(intent.body.files ?? {}).map(([path, text]) => {
            const read = readIntent(path, String(text));
            return (
              <div key={path}>
                {read ? <IntentSummary intent={read} /> : <pre className="bld-pre">{String(text)}</pre>}
                {read && (
                  <details className="intent-draft__yaml">
                    <summary>{t.showYaml}</summary>
                    <pre className="bld-pre">{String(text)}</pre>
                  </details>
                )}
              </div>
            );
          })}
        </section>
      )}
      {intent && gateUnder("intent_accepted")}
      {facts && <Sources projectId={projectId} datasets={facts.body.datasets ?? {}} reads={reads} />}

      <section aria-labelledby="bld-timeline">
        <h2 id="bld-timeline" className="bld-h3">{t.timeline}</h2>
        <ol className="bld-tasks">
          {data.tasks.map((task) => (
            <li key={task.id}>
              <span>{(task.outcome === "running" ? t.moving[task.move] : t.move[task.move]) ?? task.move}</span>
              <span className={`bld-outcome bld-outcome--${task.outcome}`}>{t.outcome[task.outcome] ?? task.outcome}</span>
              {(task.code_audit.problems ?? []).length > 0 && (
                <ul className="bld-muted">{task.code_audit.problems!.map((p, i) => <li key={i}>{p}</li>)}</ul>
              )}
              {(task.director_review.reasons ?? []).length > 0 && !task.director_review.ok && (
                <ul className="bld-muted">{task.director_review.reasons!.map((p, i) => <li key={i}>{p}</li>)}</ul>
              )}
              {task.error && <p className="bld-error">{task.error}</p>}
            </li>
          ))}
          {data.decisions.map((d) => (
            <li key={d.id}><span>{t.decided(d.person.username ?? "", d.gate, d.decision)}</span>{d.note && <span className="bld-muted">: {d.note}</span>}</li>
          ))}
        </ol>
      </section>
    </div>
  );
}

export function BuilderPage() {
  const { projectId = "", goalId } = useParams();
  const navigate = useNavigate();
  const goals = useGoals(projectId);
  const start = useStartGoal(projectId);
  const advance = useAdvanceGoal(projectId);
  const [params, setParams] = useSearchParams();
  const [want, setWant] = useState(() => params.get("want") ?? "");
  // Once in the field, the request leaves the address: reload does not bring it back.
  useEffect(() => {
    if (params.has("want")) {
      const rest = new URLSearchParams(params);
      rest.delete("want");
      setParams(rest, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the arrival matters
  }, []);
  // The open goal's own state, polled while the agents work: the list read once
  // would keep saying "Starting" beside a goal that waits for a decision.
  const { data: open } = useGoal(projectId, goalId ?? null);
  const { data: ai } = useAISettings();
  const noModel = ai !== undefined && !ai.configured;
  const begin = async () => {
    const goal = await start.mutateAsync({ request: want });
    setWant("");
    navigate(routes.build(projectId, goal.id));
    advance.mutate(goal.id);
  };
  return (
    <PageContainer>
      <PageHeader title={t.title} description={t.description} />
      {noModel && (
        <p role="status" className="bld-notice">
          {t.noModel} <Link to={routes.serverSettings("ai")}>{t.chooseModel}</Link>
        </p>
      )}
      <div className="bld-layout">
        <aside className="bld-side">
          <form className="bld-card" onSubmit={(e) => { e.preventDefault(); void begin(); }}>
            <label className="bld-label">
              {t.wantLabel}
              <textarea value={want} onChange={(e) => setWant(e.target.value)} rows={4} placeholder={t.wantPlaceholder} />
            </label>
            <PermittedButton permission="ai.use" type="submit" variant="primary" loading={start.isPending} disabled={noModel || want.trim().length < 3}>
              {t.start}
            </PermittedButton>
            {start.isError && <p role="alert" className="bld-error">{apiErrorMessage(start.error)}</p>}
          </form>
          <nav aria-label={t.goals}>
            <h2 className="bld-h3">{t.goals}</h2>
            {goals.data && goals.data.length === 0 && <p className="bld-muted">{t.noGoals}</p>}
            <ul className="bld-goals">
              {goals.data?.map((g) => (
                <li key={g.id} className={g.id === goalId ? "is-on" : undefined}>
                  <Link to={routes.build(projectId, g.id)}>{g.request}</Link>
                  <span className="bld-muted">{stateOf(g.id === goalId && open ? open.goal.state : g.state)}</span>
                  {formatRelative(g.created_at) && (
                    <time className="bld-muted" dateTime={g.created_at}>{formatRelative(g.created_at)}</time>
                  )}
                </li>
              ))}
            </ul>
          </nav>
        </aside>
        <div className="bld-main">
          {goalId ? <Timeline projectId={projectId} goalId={goalId} /> : <OtherStarts projectId={projectId} />}
        </div>
      </div>
    </PageContainer>
  );
}
