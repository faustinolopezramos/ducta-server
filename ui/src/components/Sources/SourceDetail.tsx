import { useState } from "react";
import { Link } from "react-router-dom";
import { IconAlertCircle } from "@tabler/icons-react";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { PermittedButton } from "../ui/PermittedButton";
import { expiry, readersOf, useDeleteSource, useSource, type Source } from "../../api/sourcesApi";
import { useMakeLive } from "../../api/connectionsApi";
import { connectionsText as ct } from "../../i18n/connections.en";
import { apiErrorMessage } from "../../api/mutations/errors";
import { routes } from "../../utils/routes";
import { sourcesText as t } from "../../i18n/sources.en";
import { StatusChip } from "./StatusChip";
import { ColumnChips } from "./PreviewTable";
import { UseInPipelineDialog } from "./UseInPipelineDialog";

function when(iso?: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}

function origin(source: Source): string {
  if (source.kind === "file") {
    const options = (source.config.options ?? {}) as { sheet?: string };
    return `${t.kind.file} · ${String(source.config.filename ?? "")}${options.sheet ? `, ${t.sheet} ${options.sheet}` : ""}`;
  }
  const where = source.kind === "sqlite" ? source.config.path : `${source.config.host}/${source.config.database}`;
  return `${t.kind[source.kind]} · ${String(where ?? "")}`;
}

/** One source: its status, what it brought in, and what to do when it failed. */
export function SourceDetail({
  projectId,
  sourceId,
  onRemoved,
  onImportTables,
}: {
  projectId: string;
  sourceId: string;
  onRemoved: () => void;
  onImportTables: (source: Source) => void;
}) {
  const { data: source, error } = useSource(projectId, sourceId);
  const remove = useDeleteSource(projectId);
  const [confirm, setConfirm] = useState(false);
  const [withData, setWithData] = useState(true);
  const [useIn, setUseIn] = useState<string[] | null>(null);
  if (error) return <p role="alert" className="src-error">{apiErrorMessage(error)}</p>;
  if (!source) return null;
  const d = source.details ?? {};
  const columns = d.columns ?? d.tables?.flatMap((tb) => tb.columns) ?? [];
  const datasets = d.tables?.length
    ? d.tables.map((tb) => ({ dataset: tb.dataset, label: tb.table, columns: tb.columns }))
    : (d.datasets ?? []).map((ds) => ({ dataset: ds, label: source.name, columns }));
  const readers = readersOf(source);
  const exp = expiry(source);
  const removeDescription = readers.length ? (
    <>
      {t.removeUsedDescription}
      <span className="src-readers">
        {t.readBy}: {readers.join(", ")}
      </span>
    </>
  ) : (
    <>
      {t.removeUnusedHelp} {t.removeDescription}
      {datasets.length > 0 && (
        <label className="src-confirm-check">
          <input type="checkbox" checked={withData} onChange={(e) => setWithData(e.target.checked)} />
          {t.removeWithData(source.status === "ready" ? d.rows ?? null : null)}
        </label>
      )}
    </>
  );

  return (
    <div className="src-flow">
      <header className="src-detail__head">
        <div>
          <div className="src-detail__title">
            <h2 className="src-h1">{source.name}</h2>
            <StatusChip status={source.status} />
            {exp && (
              <span className={`src-temp${exp.expired ? " is-expired" : ""}`}>
                {exp.expired ? t.expired : t.temporaryChip(exp.days)}
              </span>
            )}
          </div>
          <p className="src-muted">
            {[source.description, origin(source), t.addedBy(source.owner), when(source.created_at)]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        <div className="src-actions">
          {source.kind !== "file" && source.status !== "importing" && (
            <PermittedButton permission="source.write" variant="secondary" onClick={() => onImportTables(source)}>
              {t.importAgain}
            </PermittedButton>
          )}
          <PermittedButton
            permission="source.write"
            variant="ghost"
            disabled={source.status === "importing"}
            onClick={() => {
              setWithData(true);
              setConfirm(true);
            }}
          >
            {t.remove}
          </PermittedButton>
          {(source.status === "ready" || source.status === "connected") && datasets.length > 0 && (
            <PermittedButton permission="pipeline.write" variant="primary" onClick={() => setUseIn(datasets.map((x) => x.dataset))}>
              {t.useInPipeline}
            </PermittedButton>
          )}
        </div>
      </header>

      {source.connection_id && <LiveTables projectId={projectId} source={source} />}

      {source.status === "failed" && d.last_error && (
        <div role="alert" className="src-fail">
          <IconAlertCircle size={20} aria-hidden="true" />
          <div>
            <strong>{t.failedTitle(source.name)}</strong>
            <p>{d.last_error}</p>
          </div>
        </div>
      )}

      {source.status === "ready" && (
        <div className="src-stats">
          <div className="src-stat"><span>{t.rowsImported}</span><strong>{(d.rows ?? 0).toLocaleString()}</strong></div>
          {!!d.skipped_rows && (
            <div className="src-stat"><span>{t.rowsLeftOut}</span><strong className="is-warn">{d.skipped_rows.toLocaleString()}</strong></div>
          )}
          <div className="src-stat"><span>{t.columnsCount}</span><strong>{columns.length}</strong></div>
          <div className="src-stat"><span>{t.lastImported}</span><strong className="is-small">{when(d.imported_at)}</strong></div>
        </div>
      )}

      {datasets.length > 0 && (
        <section className="src-card" aria-labelledby="src-ds">
          <h3 id="src-ds" className="src-h3">{t.datasetsHere}</h3>
          <ul className="src-datasets">
            {datasets.map((ds) => (
              <li key={ds.dataset}>
                <div>
                  <strong>{ds.label}</strong>
                  <code>{ds.dataset}</code>
                </div>
                <ColumnChips columns={ds.columns} />
                <div className="src-datasets__actions">
                  <Link className="src-button-link" to={routes.dataset(projectId, ds.dataset)}>
                    {t.explore}
                  </Link>
                  {datasets.length > 1 && (source.status === "ready" || source.status === "connected") && (
                    <PermittedButton permission="pipeline.write" variant="ghost" size="sm" onClick={() => setUseIn([ds.dataset])}>
                      {t.useInPipeline}
                    </PermittedButton>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <ConfirmDialog
        open={confirm}
        title={t.removeTitle}
        description={removeDescription}
        confirmLabel={t.remove}
        tone="danger"
        pending={remove.isPending}
        onCancel={() => setConfirm(false)}
        onConfirm={() =>
          remove.mutate(
            { id: source.id, data: !readers.length && withData && datasets.length ? "delete" : "keep" },
            { onSuccess: onRemoved, onSettled: () => setConfirm(false) },
          )
        }
      />
      {useIn && <UseInPipelineDialog projectId={projectId} datasets={useIn} onClose={() => setUseIn(null)} />}
      {remove.isError && <p role="alert" className="src-error">{apiErrorMessage(remove.error)}</p>}
    </div>
  );
}


/** Read tables live at run time: the engine reads them; the server gives
 *  each run the credential. Nothing is copied. */
function LiveTables({ projectId, source }: { projectId: string; source: Source }) {
  const live = useMakeLive(projectId);
  const [tables, setTables] = useState("");
  const current = ((source.details as any)?.live ?? []) as string[];
  const submit = () => {
    const parsed = tables.split(",").map((s) => s.trim()).filter(Boolean).map((s) => {
      const parts = s.split(".");
      return parts.length > 1 ? { schema: parts.slice(0, -1).join("."), table: parts[parts.length - 1] } : { schema: null, table: s };
    });
    live.mutate({ sourceId: source.id, tables: parsed }, { onSuccess: () => setTables("") });
  };
  return (
    <section className="src-card" aria-labelledby="src-live">
      <h3 id="src-live" className="src-h3">{ct.live}</h3>
      {current.length > 0 && <p className="src-muted">{current.join(", ")}</p>}
      <label className="src-label">
        {ct.liveTables}
        <input value={tables} onChange={(e) => setTables(e.target.value)} />
      </label>
      <PermittedButton permission="source.write" variant="secondary" loading={live.isPending} disabled={!tables.trim()} onClick={submit}>
        {ct.live}
      </PermittedButton>
      {live.isSuccess && <p className="src-muted" role="status">{ct.liveDone((live.data as any)?.details?.live?.length ?? 0)}</p>}
      {live.isError && <p role="alert" className="src-error">{apiErrorMessage(live.error)}</p>}
    </section>
  );
}
