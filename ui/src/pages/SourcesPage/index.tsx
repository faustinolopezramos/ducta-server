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
import { SourceList } from "../../components/Sources/SourceList";
import { useSources, useSource, useDiscardUpload, useUploadPreview, type Source, type Upload } from "../../api/sourcesApi";
import { routes } from "../../utils/routes";
import { sourcesText as t } from "../../i18n/sources.en";
import "../../components/Sources/sources.css";

/**
 * CONNECT: a project's data sources. Each step is in the address, so Back works:
 * `?source_id=<id>` one source, `?add=file&upload=<id>` checking a file before
 * importing it, `?add=database[&source_id=<id>]` connecting a database.
 * Not `?source=`: that names the workspace everywhere in the app, and a reload
 * would have taken the source's id for the workspace.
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
  const sourceId = params.get("source_id");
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
    go({ source_id: source.id });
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
        onOpenSource={(id) => {
          discard.mutate(uploaded.upload_id);
          setUpload(null);
          go({ source_id: id });
        }}
      />
    );
  } else if (add === "database") {
    body = (
      <DatabaseImport
        projectId={projectId}
        source={editing}
        onSaved={(s) => go({ add: "database", source_id: s.id })}
        onImported={toSource}
      />
    );
  } else if (sourceId) {
    body = (
      <SourceDetail
        projectId={projectId}
        sourceId={sourceId}
        onRemoved={toList}
        onImportTables={(s) => go({ add: "database", source_id: s.id })}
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
        <SourceList projectId={projectId} sources={sources} open={(id) => go({ source_id: id })} />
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
