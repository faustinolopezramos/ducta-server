import { useState } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { IconDots } from "@tabler/icons-react";
import { PageContainer, PageHeader } from "../../components/ui";
import { Tabs, TabPanel, type TabItem } from "../../components/ui/Tabs";
import { Menu } from "../../components/ui/Menu";
import { SegmentedControl } from "../../components/ui/SegmentedControl";
import { PermittedButton } from "../../components/ui/PermittedButton";
import { DataTab } from "../../components/Understand/DataTab";
import { ModelTab } from "../../components/Understand/ModelTab";
import { RelationshipsTab } from "../../components/Understand/RelationshipsTab";
import { ReviewTab } from "../../components/Understand/ReviewTab";
import {
  downloadDictionary,
  problemsOf,
  useProfileDataset,
  useRelationships,
  useReview,
  useSuggest,
  useUnderstandDatasets,
} from "../../api/understandApi";
import { understandText as ut } from "../../i18n/understand.en";
import { routes, type DataTab as Tab } from "../../utils/routes";
import { SourcesPage } from "../SourcesPage";
import { ConnectionsPanel } from "../../components/Connections/ConnectionsPanel";
import { CatalogTab } from "./CatalogTab";
import "../../components/Understand/understand.css";
import "./data.css";

const TABS: Tab[] = ["catalog", "sources", "profile", "relationships", "metrics", "connections"];

const LABELS: Record<Tab, string> = {
  catalog: "Catalog",
  sources: "Sources",
  profile: "Profile",
  relationships: "Relationships",
  metrics: "Metrics",
  connections: "Connections",
};

/**
 * DATA — everything about a project's datasets, behind one rail item:
 * the catalog its pipelines declare, the files and databases added to it, what
 * the data contains (profile), how tables relate, the metrics that give the
 * numbers their meaning, and the database connections ingestion reads from.
 * The tab is the path (`/p/:id/data/:tab`); what is open is `?item=`.
 */
export function DataPage() {
  const { projectId = "", tab: raw } = useParams<{ projectId: string; tab?: string }>();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = raw as Tab;
  const item = params.get("item");
  const view = params.get("view") === "review" ? "review" : "definitions";

  const { data: datasets = [] } = useUnderstandDatasets(projectId);
  const { data: relationships = [] } = useRelationships(projectId);
  const { data: review } = useReview(projectId);
  const profile = useProfileDataset(projectId);
  const suggest = useSuggest(projectId);
  const [profilingAll, setProfilingAll] = useState(false);

  if (!TABS.includes(tab)) return <Navigate to={routes.data(projectId)} replace />;

  const go = (next: Tab, query?: Record<string, string>) => navigate(routes.data(projectId, next, query));
  const toReview = relationships.filter((r) => r.status === "suggested").length;
  const pending = (review?.definitions.length ?? 0) + (review?.relationships.length ?? 0);

  const items: TabItem<Tab>[] = TABS.map((id) => ({
    id,
    label: LABELS[id],
    ...(id === "relationships" && toReview ? { count: toReview, hint: `${toReview} to review` } : {}),
    ...(id === "metrics" && pending ? { count: pending, hint: `${pending} waiting for review` } : {}),
  }));
  const tabs = <Tabs items={items} value={tab} onChange={(id) => go(id)} label="Data" />;
  const header = { title: "Data", tabs };

  // Sources and Connections are pages with their own flows and actions; they take this header.
  if (tab === "sources") return <SourcesPage header={header} />;
  // Connections managed apart from projects (ADR 0003): one system, no secret on disk.
  if (tab === "connections")
    return (
      <PageContainer>
        <PageHeader title={header.title} tabs={header.tabs} />
        <ConnectionsPanel projectId={projectId ?? ""} />
      </PageContainer>
    );

  const profileAll = async () => {
    setProfilingAll(true);
    try {
      for (const d of datasets.filter((x) => x.readable && !x.profile?.current)) {
        await profile.mutateAsync({ dataset: d.name }).catch(() => undefined);
      }
    } finally {
      setProfilingAll(false);
    }
  };

  const more = (
    <Menu
      trigger={<IconDots size={16} aria-hidden="true" />}
      triggerLabel="More data actions"
      triggerClassName="tui-btn tui-btn--secondary tui-btn--md tui-btn--icon"
      items={[
        { key: "dict", label: `${ut.download} ${ut.dictionary} (CSV)`, onSelect: () => downloadDictionary(projectId, "csv") },
        { key: "suggest", label: suggest.isPending ? ut.suggesting : ut.suggest, onSelect: () => suggest.mutate(undefined) },
      ]}
    />
  );

  const actions =
    tab === "profile" ? (
      <div className="und-actions">
        {more}
        <PermittedButton permission="understand.run" variant="primary" disabled={profilingAll || !datasets.length} onClick={profileAll}>
          {profilingAll ? ut.profiling : ut.profileAll}
        </PermittedButton>
      </div>
    ) : tab === "relationships" || tab === "metrics" ? (
      <div className="und-actions">{more}</div>
    ) : undefined;

  const suggested = suggest.data ?? null;

  return (
    <PageContainer>
      <PageHeader title="Data" actions={actions} tabs={tabs} />
      {suggest.isError && <p role="alert" className="und-error">{problemsOf(suggest.error).join("; ")}</p>}
      {suggested && (
        <div role="status" className="und-banner">
          {ut.suggested(suggested.definitions.length, suggested.relationships.length)}
          {suggested.dropped.length > 0 && ` ${ut.dropped(suggested.dropped.length)}`}{" "}
          <button type="button" className="und-link" onClick={() => go("metrics", { view: "review" })}>{ut.tabs.review}</button>
        </div>
      )}
      <TabPanel id={tab}>
        {tab === "catalog" && <CatalogTab projectId={projectId} />}
        {tab === "profile" && (
          <DataTab projectId={projectId} selected={item} onSelect={(name) => setParams({ item: name })} />
        )}
        {tab === "relationships" && <RelationshipsTab projectId={projectId} />}
        {tab === "metrics" && (
          <>
            <div className="data-subnav">
              <SegmentedControl
                aria-label="Metrics view"
                value={view}
                onChange={(v) => setParams(v === "review" ? { view: "review" } : {})}
                options={[
                  { value: "definitions", label: "Definitions" },
                  { value: "review", label: "Waiting for review", count: pending || undefined },
                ]}
              />
            </div>
            {view === "review" ? (
              <ReviewTab projectId={projectId} onOpen={(id) => setParams({ item: id })} />
            ) : (
              <ModelTab projectId={projectId} selected={item} onSelect={(id) => setParams(id ? { item: id } : {})} />
            )}
          </>
        )}
      </TabPanel>
    </PageContainer>
  );
}

/** Old UNDERSTAND links (`/understand?tab=model&item=x`) land on the matching DATA tab. */
export function UnderstandRedirect() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [params] = useSearchParams();
  const map: Record<string, Tab> = { data: "profile", relationships: "relationships", model: "metrics", review: "metrics" };
  const old = params.get("tab") ?? "data";
  const item = params.get("item");
  const query: Record<string, string> = {};
  if (item) query.item = item;
  if (old === "review") query.view = "review";
  return <Navigate to={routes.data(projectId, map[old] ?? "profile", query)} replace />;
}
