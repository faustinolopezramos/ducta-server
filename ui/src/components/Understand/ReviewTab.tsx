import { useState } from "react";
import { useCurrentUser } from "../../api/queries/auth";
import {
  problemsOf,
  useDecideRelationship,
  useDecideRevision,
  useExport,
  useReview,
  type Definition,
  type ExportPlan,
} from "../../api/understandApi";
import { PermittedButton } from "../ui/PermittedButton";
import { understandText as t } from "../../i18n/understand.en";
import { Chip } from "./bits";
import "./ReviewTab.styles.css";

type Filter = "all" | "ai" | "people";

/** One line that says what a revision defines, from its body. */
export function summary(d: Definition): string {
  const b = (d.current?.body ?? {}) as Record<string, unknown>;
  const filters = ((b.filters as { column: string; op: string; value?: unknown }[]) ?? [])
    .map((f) => `${f.column} ${f.op}${f.value === undefined ? "" : ` ${JSON.stringify(f.value)}`}`)
    .join(" and ");
  switch (d.kind) {
    case "metric":
      if (b.expression) return String(b.expression);
      return `${b.aggregation} of ${b.dataset}${b.column ? ` · ${b.column}` : ""}${filters ? ` where ${filters}` : ""}`;
    case "kpi":
      return `${b.metric}, target ${b.target} a ${b.period ?? "month"}, ${b.direction === "down" ? "lower" : "higher"} is better`;
    case "rule":
      return `${b.description ?? ""}${b.check ? ` (check: ${JSON.stringify(b.check)})` : ""}`;
    case "synonym":
      return `means ${((b.targets as string[]) ?? []).join(", ")}`;
    case "column":
      return `"${b.description ?? ""}"${b.classification ? ` · ${b.classification}` : ""}`;
    default:
      return String(b.description ?? "");
  }
}

function Decision({ projectId, d, userId, isAdmin }: { projectId: string; d: Definition; userId?: string; isAdmin: boolean }) {
  const decide = useDecideRevision(projectId);
  const rev = d.current!;
  if (rev.author_id && rev.author_id === userId && !isAdmin) return <span className="und-dim">{t.ownRevision}</span>;
  return (
    <div className="und-actions">
      <PermittedButton permission="semantic.approve" size="sm" disabled={decide.isPending}
        onClick={() => decide.mutate({ id: d.id, number: rev.number, decision: "reject" })}>{t.reject}</PermittedButton>
      <PermittedButton permission="semantic.approve" size="sm" variant="primary" disabled={decide.isPending}
        onClick={() => decide.mutate({ id: d.id, number: rev.number, decision: "approve" })}>{t.approve}</PermittedButton>
      {decide.isError && <span role="alert" className="und-error">{problemsOf(decide.error).join("; ")}</span>}
    </div>
  );
}

function Export({ projectId }: { projectId: string }) {
  const run = useExport(projectId);
  const plan: ExportPlan | null = run.data ?? null;
  return (
    <section className="und-card" aria-label={t.exportTitle}>
      <div className="und-actions">
        <h2 className="und-grow review-tab__s1" >{t.exportTitle}</h2>
        <PermittedButton permission="semantic.write" disabled={run.isPending} onClick={() => run.mutate(true)}>
          {t.exportTitle}
        </PermittedButton>
      </div>
      {run.isError && <p role="alert" className="und-error">{problemsOf(run.error).join("; ")}</p>}
      {plan && (plan.applied ? (
        <p className="und-muted">{t.exportDone}</p>
      ) : plan.changes.length ? (
        <>
          <p className="und-muted">{t.exportPreview}</p>
          <ul className="und-list-plain">
            {plan.changes.map((c, i) => <li key={i}><span className="und-mono">{c.dataset}</span>: {c.what} → {typeof c.after === "string" ? c.after : JSON.stringify(c.after)}</li>)}
          </ul>
          <div className="und-actions">
            <PermittedButton permission="semantic.write" variant="primary" disabled={run.isPending} onClick={() => run.mutate(false)}>
              {t.exportApply}
            </PermittedButton>
          </div>
        </>
      ) : (
        <p className="und-muted">{t.exportNothing}</p>
      ))}
      {plan?.notes.map((n) => <p key={n} className="und-muted">{n}</p>)}
    </section>
  );
}

export function ReviewTab({ projectId, onOpen }: { projectId: string; onOpen: (id: string) => void }) {
  const { data } = useReview(projectId);
  const { data: me } = useCurrentUser();
  const decideRel = useDecideRelationship(projectId);
  const [filter, setFilter] = useState<Filter>("all");
  const defs = data?.definitions ?? [];
  const rels = data?.relationships ?? [];
  const fromAi = defs.filter((d) => d.current?.origin === "ai").length + rels.filter((r) => r.origin === "ai").length;
  const total = defs.length + rels.length;
  const keep = (origin: string) => filter === "all" || (filter === "ai" ? origin === "ai" : origin !== "ai");
  const isAdmin = !!me?.permissions?.includes("*");
  return (
    <div className="und-main">
      <div className="und-pills" role="group" aria-label={t.show}>
        <span className="und-label">{t.show}</span>
        <button type="button" className="und-pill" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>{t.all(total)}</button>
        <button type="button" className="und-pill" aria-pressed={filter === "ai"} onClick={() => setFilter("ai")}>{t.fromAi(fromAi)}</button>
        <button type="button" className="und-pill" aria-pressed={filter === "people"} onClick={() => setFilter("people")}>{t.fromPeople(total - fromAi)}</button>
      </div>
      {total === 0 ? (
        <p className="und-muted">{t.nothingToReview}</p>
      ) : (
        <div className="und-table-box">
          <table className="und-table">
            <thead>
              <tr><th scope="col">{t.proposal}</th><th scope="col">{t.kind}</th><th scope="col">{t.from}</th><th scope="col">{t.decision}</th></tr>
            </thead>
            <tbody>
              {defs.filter((d) => keep(d.current?.origin ?? "user")).map((d) => (
                <tr key={d.id}>
                  <td>
                    <button type="button" className="und-link review-tab__s2" onClick={() => onOpen(d.id)}>{d.name}</button>
                    <div className="und-dim">{summary(d)}</div>
                  </td>
                  <td>{t.kindLabel[d.kind]}</td>
                  <td>
                    {d.current?.origin === "ai"
                      ? <><Chip status="suggested">{t.ai}</Chip> <span className="und-dim">{d.current?.model} · {t.statisticsOnly}</span></>
                      : <><Chip status="draft">{t.person}</Chip> <span className="und-dim">{d.current?.author} · revision {d.current?.number}</span></>}
                  </td>
                  <td><Decision projectId={projectId} d={d} userId={me?.id} isAdmin={isAdmin} /></td>
                </tr>
              ))}
              {rels.filter((r) => keep(r.origin)).map((r) => (
                <tr key={r.id}>
                  <td>
                    <div className="und-mono review-tab__s3" >{r.from_dataset}.{r.from_column} → {r.to_dataset}.{r.to_column}</div>
                    <div className="und-dim">{r.evidence[0] ?? ""}</div>
                  </td>
                  <td>Relationship{r.confidence != null ? ` · ${r.confidence.toFixed(2)}` : ""}</td>
                  <td>{r.origin === "ai" ? <Chip status="suggested">{t.ai}</Chip> : <Chip status="draft">{t.foundBy[r.origin]}</Chip>}</td>
                  <td>
                    <div className="und-actions">
                      <PermittedButton permission="semantic.approve" size="sm" disabled={decideRel.isPending} onClick={() => decideRel.mutate({ id: r.id, decision: "reject" })}>{t.reject}</PermittedButton>
                      <PermittedButton permission="semantic.approve" size="sm" variant="primary" disabled={decideRel.isPending} onClick={() => decideRel.mutate({ id: r.id, decision: "confirm" })}>{t.confirm}</PermittedButton>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="und-muted">{t.aiNote}</p>
      <Export projectId={projectId} />
    </div>
  );
}
