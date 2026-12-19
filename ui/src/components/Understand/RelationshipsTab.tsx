import { problemsOf, useDecideRelationship, useDiscover, useRelationships, type Relationship } from "../../api/understandApi";
import { IconArrowsJoin } from "@tabler/icons-react";
import { EmptyState } from "../ui/EmptyState";
import { PermittedButton } from "../ui/PermittedButton";
import { understandText as t } from "../../i18n/understand.en";
import { Chip, ago } from "./bits";
import "./RelationshipsTab.styles.css";

const short = (dataset: string) => dataset.split(".").pop() ?? dataset;

/** Tables as boxes joined by their relationships (solid: confirmed; dashed: suggested).
 *  Each table that points at others is drawn once, with the tables it points at below it. */
function Map({ items }: { items: Relationship[] }) {
  const live = items.filter((r) => r.status !== "rejected");
  if (!live.length) return null;
  const byChild = new globalThis.Map<string, Relationship[]>();
  for (const r of live) byChild.set(r.from_dataset, [...(byChild.get(r.from_dataset) ?? []), r]);
  return (
    <section className="und-card relationships-tab__s1" aria-label={t.map} >
      <h2>{t.map}</h2>
      {[...byChild.entries()].map(([child, rels]) => (
        <div key={child} className="und-tree">
          <div className="und-map__node"><strong>{short(child)}</strong></div>
          <ul className="und-tree__branches">
            {rels.map((r) => (
              <li key={r.id} className={`und-tree__branch${r.status === "confirmed" ? "" : " is-dashed"}`}
                aria-label={`${r.from_dataset}.${r.from_column} → ${r.to_dataset}.${r.to_column}, ${r.status}`}>
                <Chip status={r.status}>
                  {r.from_column} · {r.status === "confirmed" ? t.confirmed : `${t.suggestedRelationship}${r.confidence != null ? ` ${r.confidence.toFixed(2)}` : ""}`}
                </Chip>
                <div className="und-map__node"><strong>{short(r.to_dataset)}</strong><small>{r.to_column}</small></div>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <p className="und-muted">{t.mapLegend}</p>
    </section>
  );
}

function Card({ projectId, r }: { projectId: string; r: Relationship }) {
  const decide = useDecideRelationship(projectId);
  const pending = r.status === "suggested";
  return (
    <article className={`und-card${pending ? " is-warn" : ""}`} aria-label={`${r.from_dataset}.${r.from_column} → ${r.to_dataset}.${r.to_column}`}>
      <div className="und-actions">
        <span className="und-mono und-grow relationships-tab__s2" >
          {r.from_dataset}.{r.from_column} → {r.to_dataset}.{r.to_column}
        </span>
        {r.confidence != null && (
          <span className="und-meter">
            {t.confidence}
            <span className="und-meter__bar" aria-hidden="true"><span className={r.confidence < 0.8 ? "is-low" : undefined} style={{ width: `${Math.round(r.confidence * 100)}%` }} /></span>
            <strong>{r.confidence.toFixed(2)}</strong>
          </span>
        )}
        {!pending && <Chip status={r.status}>{r.status === "confirmed" ? t.confirmed : t.rejected}</Chip>}
      </div>
      {r.evidence.length > 0 && (
        <ul className="und-evidence">{r.evidence.map((e, i) => <li key={i}>{e}</li>)}</ul>
      )}
      <div className="und-actions">
        <span className="und-grow">
          {pending ? `${t.foundBy[r.origin] ?? r.origin}${r.model ? ` (${r.model})` : ""} · ${ago(r.created_at)}` : `${t.decidedBy(r.decided_by ?? "—")} · ${ago(r.decided_at)}`}
        </span>
        {pending && (
          <>
            <PermittedButton permission="semantic.approve" disabled={decide.isPending} onClick={() => decide.mutate({ id: r.id, decision: "reject" })}>{t.reject}</PermittedButton>
            <PermittedButton permission="semantic.approve" variant="primary" disabled={decide.isPending} onClick={() => decide.mutate({ id: r.id, decision: "confirm" })}>{t.confirm}</PermittedButton>
          </>
        )}
      </div>
      {decide.isError && <p role="alert" className="und-error">{problemsOf(decide.error).join("; ")}</p>}
    </article>
  );
}

export function RelationshipsTab({ projectId }: { projectId: string }) {
  const { data: items = [], isLoading } = useRelationships(projectId);
  const discover = useDiscover(projectId);
  const order = { suggested: 0, confirmed: 1, rejected: 2 } as const;
  const sorted = [...items].sort((a, b) => order[a.status] - order[b.status] || (b.confidence ?? 0) - (a.confidence ?? 0));
  const empty = !isLoading && !items.length;
  const find = (
    <PermittedButton permission="understand.run" variant="primary" disabled={discover.isPending} onClick={() => discover.mutate(undefined)}>
      {discover.isPending ? t.finding : t.findRelationships}
    </PermittedButton>
  );
  return (
    <div className="und-main">
      {!empty && (
        <div className="und-actions">
          <span className="und-grow" />
          {find}
        </div>
      )}
      {discover.isError && <p role="alert" className="und-error">{problemsOf(discover.error).join("; ")}</p>}
      {empty && <EmptyState icon={IconArrowsJoin} title={t.noRelationships} description={t.noRelationshipsHelp} action={find} />}
      <div className="und-layout">
        <Map items={items} />
        <section className="und-main" aria-label="Relationship list">
          {sorted.map((r) => <Card key={r.id} projectId={projectId} r={r} />)}
        </section>
      </div>
    </div>
  );
}
