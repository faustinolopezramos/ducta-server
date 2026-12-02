import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { IconDatabase, IconPlus } from "@tabler/icons-react";
import { PageContainer, PageHeader } from "../../components/ui";
import type { SectionHeader } from "../../components/App/SectionTabs";
import { EmptyState } from "../../components/ui/EmptyState";
import { PermittedButton } from "../../components/ui/PermittedButton";
import { AddSourceDialog } from "../../components/Sources/AddSourceDialog";
import { DatabaseImport } from "../../components/Sources/DatabaseImport";
import { EngineCard } from "../../components/Sources/EngineCard";
import { FileImport } from "../../components/Sources/FileImport";
import { SourceDetail } from "../../components/Sources/SourceDetail";
import { StatusChip } from "../../components/Sources/StatusChip";
import { useSources, useSource, useDiscardUpload, useUploadPreview, type Source, type Upload } from "../../api/sourcesApi";
import { routes } from "../../utils/routes";
import { sourcesText as t } from "../../i18n/sources.en";
import "../../components/Sources/sources.css";

function kindLine(source: Source): string {
  if (source.kind === "file") return `${String(source.config.format ?? "file").toUpperCase()} · ${String(source.config.filename ?? "")}`;
  const tables = source.details?.tables?.length;
  return `${t.kind[source.kind]}${tables ? ` · ${tables} table${tables === 1 ? "" : "s"}` : ""}`;
}

function ago(iso: string): string {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (!Number.isFinite(minutes) || minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

/** The project's sources: counts, then one row per source. */
function SourceList({ sources, open }: { sources: Source[]; open: (id: string) => void }) {
  const datasets = sources.reduce((n, s) => n + (s.details?.datasets?.length ?? 0), 0);
  const attention = sources.filter((s) => s.status === "failed").length;
  return (
    <>
      <div className="src-stats">
        <div className="src-stat"><span>{t.statSources}</span><strong>{sources.length}</strong></div>
        <div className="src-stat"><span>{t.statDatasets}</span><strong>{datasets}</strong></div>
        <div className="src-stat"><span>{t.statAttention}</span><strong className={attention ? "is-err" : undefined}>{attention}</strong></div>
      </div>
      <section className="src-card src-list" aria-label={t.title}>
        <table>
          <thead>
            <tr>
              <th scope="col">{t.columns.name}</th>
              <th scope="col">{t.columns.type}</th>
              <th scope="col">{t.columns.status}</th>
              <th scope="col" className="is-num">{t.columns.rows}</th>
              <th scope="col">{t.columns.added}</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s.id}>
                <td>
                  <Link to={`?source=${encodeURIComponent(s.id)}`} onClick={() => open(s.id)} className="src-list__name">
                    {s.name}
                  </Link>
                  <span className={s.status === "failed" ? "src-list__sub is-err" : "src-list__sub"}>
                    {s.status === "failed" ? s.details?.last_error : s.description}
                  </span>
                </td>
                <td>{kindLine(s)}</td>
                <td><StatusChip status={s.status} /></td>
                <td className="is-num">{s.status === "ready" ? (s.details?.rows ?? 0).toLocaleString() : "—"}</td>
                <td>{[s.owner, ago(s.created_at)].filter(Boolean).join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

/**
 * CONNECT: a project's data sources. Each step is in the address, so Back works:
 * `?source=<id>` one source, `?add=file&upload=<id>` checking a file before
 * importing it, `?add=database[&source=<id>]` connecting a database.
 */
export function SourcesPage({ header }: { header?: SectionHeader } = {}) {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [params, setParams] = useSearchParams();
  const { data: sources = [], isLoading } = useSources(projectId);
  // `?add=new` (from AI › Start from data) opens the add dialog straight away.
  const [dialog, setDialog] = useState(() => params.get("add") === "new");
  const [upload, setUpload] = useState<Upload | null>(null);
  const discard = useDiscardUpload(projectId);
  const add = params.get("add");
  const sourceId = params.get("source");
  const editing = useSource(projectId, add === "database" ? sourceId : null).data ?? null;
  // A reload in the middle of checking a file: the upload is still on the server.
  const uploadId = add === "file" ? params.get("upload") : null;
  const restored = useUploadPreview(projectId, upload ? null : uploadId, {}).data ?? null;
  const current = upload ?? restored;

  const go = (next: Record<string, string>) => setParams(next);
  const toList = () => {
    setUpload(null);
    go({});
  };
  const toSource = (source: Source) => {
    setUpload(null);
    go({ source: source.id });
  };

  let body;
  if (add === "file" && current) {
    const uploaded = current;
    body = (
      <FileImport
        projectId={projectId}
        upload={uploaded}
        onImported={toSource}
        onCancel={() => {
          discard.mutate(uploaded.upload_id);
          toList();
        }}
        onAnother={() => {
          discard.mutate(uploaded.upload_id);
          setUpload(null);
          setDialog(true);
          go({});
        }}
      />
    );
  } else if (add === "database") {
    body = (
      <DatabaseImport
        projectId={projectId}
        source={editing}
        onSaved={(s) => go({ add: "database", source: s.id })}
        onImported={toSource}
      />
    );
  } else if (sourceId) {
    body = (
      <SourceDetail
        projectId={projectId}
        sourceId={sourceId}
        onRemoved={toList}
        onImportTables={(s) => go({ add: "database", source: s.id })}
      />
    );
  } else if (isLoading) {
    body = null;
  } else if (sources.length === 0) {
    body = (
      <EmptyState
        icon={IconDatabase}
        title={t.emptyTitle}
        description={
          <>
            {t.emptyDescription}{" "}
            <Link to={routes.data(projectId, "catalog")}>{t.seeCatalog}</Link>
          </>
        }
        action={
          <PermittedButton permission="source.write" variant="primary" leftIcon={<IconPlus size={16} />} onClick={() => setDialog(true)}>
            {t.add}
          </PermittedButton>
        }
      />
    );
  } else {
    body = (
      <>
        <SourceList sources={sources} open={(id) => go({ source: id })} />
        <EngineCard projectId={projectId} />
      </>
    );
  }

  const inFlow = add || sourceId;
  return (
    <PageContainer>
      <PageHeader
        title={header?.title ?? t.title}
        description={inFlow ? undefined : header?.description ?? t.description}
        tabs={inFlow ? undefined : header?.tabs}
        backTo={inFlow ? routes.data(projectId, "sources") : undefined}
        backLabel={t.back}
        actions={
          inFlow || (!isLoading && sources.length === 0) ? undefined : (
            <PermittedButton permission="source.write" variant="primary" leftIcon={<IconPlus size={16} />} onClick={() => setDialog(true)}>
              {t.add}
            </PermittedButton>
          )
        }
      />
      {body}
      {dialog && (
        <AddSourceDialog
          projectId={projectId}
          onClose={() => setDialog(false)}
          onUploaded={(u) => {
            setDialog(false);
            setUpload(u);
            go({ add: "file", upload: u.upload_id });
          }}
          onDatabase={() => {
            setDialog(false);
            go({ add: "database" });
          }}
        />
      )}
    </PageContainer>
  );
}
