/**
 * What a table is before it is imported (ADR 0003 §6): the keys its database declares,
 * and a profile of a bounded sample on request. Figures are labelled as a sample's.
 */
import { Button } from "../ui/Button";
import { useExploreTable, useTableDescribe, type Source } from "../../api/sourcesApi";
import { apiErrorMessage } from "../../api/mutations/errors";
import { sourcesText as t } from "../../i18n/sources.en";

export function TableInsight({
  projectId,
  source,
  schema,
  table,
}: {
  projectId: string;
  source: Source;
  schema: string | null;
  table: string;
}) {
  const described = useTableDescribe(projectId, source.id, schema, table);
  const explore = useExploreTable(projectId);
  const result = explore.data && explore.data.table === table && explore.data.schema === schema ? explore.data : null;
  // Older servers (and partial answers) may leave a list out: treat it as empty.
  const keys = described.data
    ? {
        primary_key: described.data.primary_key ?? [],
        foreign_keys: described.data.foreign_keys ?? [],
        comment: described.data.comment ?? null,
      }
    : null;

  return (
    <>
      <section className="src-card" aria-labelledby="src-keys">
        <h3 id="src-keys" className="src-h3">{t.declaredKeys}</h3>
        {described.isError && <p role="alert" className="src-error">{apiErrorMessage(described.error)}</p>}
        {keys && keys.primary_key.length === 0 && keys.foreign_keys.length === 0 && (
          <p className="src-muted">{t.noDeclaredKeys}</p>
        )}
        {keys && (keys.primary_key.length > 0 || keys.foreign_keys.length > 0) && (
          <ul className="src-keys">
            {keys.primary_key.length > 0 && <li>{t.primaryKey(keys.primary_key)}</li>}
            {keys.foreign_keys.map((fk) => (
              <li key={fk.columns.join(",")}>{t.foreignKey(fk.columns, fk.references.table, fk.references.columns)}</li>
            ))}
          </ul>
        )}
        {keys?.comment && <p className="src-muted">{keys.comment}</p>}
      </section>

      <section className="src-card" aria-labelledby="src-explore">
        <div className="src-card__row">
          <h3 id="src-explore" className="src-h3">{result ? t.exploreTitle(table) : t.exploreSample}</h3>
          <Button
            type="button"
            variant="secondary"
            loading={explore.isPending}
            onClick={() => explore.mutate({ id: source.id, schema, table, refresh: !!result })}
          >
            {result ? t.exploreAgain : t.exploreSample}
          </Button>
        </div>
        {explore.isError && <p role="alert" className="src-error">{apiErrorMessage(explore.error)}</p>}
        {result && (
          <>
            <p className="src-muted">{t.sampleSummary(result.sample.rows, result.sample.stopped_by, result.cached)}</p>
            <ul className="src-explore" aria-label={t.exploreTitle(table)}>
              {result.profile.columns.map((c) => (
                <li key={c.name}>
                  <span className="src-tables__name">{c.name}</span>
                  <span className="src-muted">
                    {c.kind} · {t.colNulls(c.null_rate)} · {t.colDistinct(c.distinct_count)}
                    {c.is_key_candidate ? ` · ${t.couldIdentify}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </>
  );
}
