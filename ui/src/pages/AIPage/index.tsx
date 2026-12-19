import { useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { IconBook2, IconFileDescription, IconListSearch, IconSparkles } from "@tabler/icons-react";
import { Button, EmptyState, PageContainer, PageHeader } from "../../components/ui";
import { Tabs, TabPanel } from "../../components/ui/Tabs";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { AIDraftDialog, draftLabel } from "../../components/AI/AIDraftDialog";
import { ActionRow as Action } from "../../components/AI/ActionRow";
import { NoModelNotice, useModelReady } from "../../components/AI/modelReady";
import { useAIDrafts, type AIDraftSummary } from "../../api/aiApi";
import { useServerProjectPipelines } from "../../api/queries";
import { formatRelative } from "../../utils/timeLabels";
import { routes, type AITab, type BuildStart } from "../../utils/routes";
import "./ai.css";

const TABS: { id: AITab; label: string }[] = [
  { id: "improve", label: "Improve" },
  { id: "drafts", label: "Drafts" },
];

/** `/ai/build?start=…&goal=…`, as Build takes it. */
function fromOldCreate(projectId: string, params: URLSearchParams): string {
  const start = params.get("start") as BuildStart | null;
  const goal = params.get("goal");
  return start === "goal" || !start
    ? routes.build(projectId, undefined, { want: goal })
    : routes.build(projectId, undefined, { start, goal });
}

/**
 * AI — what the model does with a project that exists: document it, review a
 * pipeline; its drafts; questions about the business (Ask); and the provider's
 * settings. Making something new is Build's, whatever it starts from.
 */
export function AIPage() {
  const { projectId = "", tab: raw } = useParams<{ projectId: string; tab?: string }>();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const tab = raw as AITab;
  // Creating moved to Build: its old address still works, with what it asked for.
  if (raw === "build") return <Navigate to={fromOldCreate(projectId, params)} replace />;
  if (!TABS.some((t) => t.id === tab)) return <Navigate to={routes.ai(projectId)} replace />;

  const tabs = (
    <Tabs items={TABS} value={tab} onChange={(id) => navigate(routes.ai(projectId, id))} label="AI" />
  );

  return (
    <PageContainer>
      <PageHeader title="AI" tabs={tabs} />
      <TabPanel id={tab}>
      {tab === "improve" && <ImproveTab projectId={projectId} />}
      {tab === "drafts" && <DraftsTab projectId={projectId} />}
      </TabPanel>
    </PageContainer>
  );
}

// ── Improve ─────────────────────────────────────────────────────────────────

function ImproveTab({ projectId }: { projectId: string }) {
  const navigate = useNavigate();
  const [dialog, setDialog] = useState(false);
  const { data: pipelinesData } = useServerProjectPipelines(projectId);
  const pipelines = Object.keys(pipelinesData?.pipelines ?? {}).sort();
  const [reviewOf, setReviewOf] = useState("");
  const { ready, blocked } = useModelReady();

  return (
    <div className="ai-hub">
      <h2 className="sr-only">Improve</h2>
      {!ready && <NoModelNotice />}
      <ul className="ai-actions-list">
        <Action
          icon={IconFileDescription}
          title="Document the project"
          action={<Button disabled={!ready} title={blocked} onClick={() => setDialog(true)}>Write descriptions</Button>}
        >
          One line for each dataset, pipeline and node that has none, and the columns that hold personal data.
        </Action>
        <Action
          icon={IconListSearch}
          title="Review a pipeline"
          action={
            <div className="ai-action__pair">
              <select
                className="input-field ai-action__select"
                aria-label="Pipeline to review"
                value={reviewOf}
                onChange={(e) => setReviewOf(e.target.value)}
              >
                <option value="">Choose a pipeline…</option>
                {pipelines.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
              <Button disabled={!reviewOf} title={reviewOf ? undefined : "Choose a pipeline first"} onClick={() => navigate(routes.pipeline(projectId, reviewOf, { review: "1" }))}>
                Review
              </Button>
            </div>
          }
        >
          Ducta's own checks first, then the model's ideas: what to add, simplify or test.
        </Action>
        <Action
          icon={IconBook2}
          title="Past drafts"
          action={<Button variant="ghost" onClick={() => navigate(routes.ai(projectId, "drafts"))}>See drafts</Button>}
        >
          Everything the model proposed in this project: applied, waiting or discarded.
        </Action>
      </ul>
      <p className="ai-hub__lead">
        To make a new result, pipeline or model, <Link to={routes.build(projectId)}>go to Build</Link>.
      </p>

      {dialog && (
        <AIDraftDialog
          projectId={projectId}
          mode={{ kind: "docs" }}
          onClose={() => setDialog(false)}
          onApplied={(pipeline) => {
            setDialog(false);
            if (pipeline) navigate(routes.pipeline(projectId, pipeline));
          }}
        />
      )}
    </div>
  );
}

// ── Drafts ──────────────────────────────────────────────────────────────────

function draftState(d: AIDraftSummary): { status: "success" | "warning" | "failed" | "idle"; label: string } {
  if (d.applied_at) return { status: "success", label: "Applied" };
  if (!d.ok) return { status: "failed", label: "Has problems" };
  if (d.kind === "blueprint") return { status: "idle", label: "Blueprint" };
  return { status: "warning", label: "Waiting" };
}

function DraftsTab({ projectId }: { projectId: string }) {
  const { data: drafts = [], isLoading } = useAIDrafts(projectId);
  const [open, setOpen] = useState<string | null>(null);
  const navigate = useNavigate();

  const columns: DataTableColumn<AIDraftSummary>[] = [
    {
      key: "state",
      header: "State",
      width: "140px",
      cell: (d) => {
        const s = draftState(d);
        return <StatusBadge status={s.status} label={s.label} size="sm" variant={s.status === "success" ? "dot" : "subtle"} />;
      },
    },
    { key: "kind", header: "Draft", width: "220px", cell: (d) => draftLabel(d) },
    { key: "request", header: "Request", cell: (d) => <span className="ai-draft-request">{d.request || "—"}</span> },
    { key: "model", header: "Model", width: "160px", cell: (d) => <span className="ai-dim-cell">{d.model}</span> },
    {
      key: "created_at",
      header: "Created",
      width: "120px",
      sortable: true,
      sortValue: (d) => d.created_at,
      cell: (d) => <span className="ai-dim-cell">{formatRelative(d.created_at) ?? d.created_at}</span>,
    },
  ];

  return (
    <>
      <DataTable
        columns={columns}
        rows={drafts}
        rowKey={(d) => d.id}
        loading={isLoading}
        onRowClick={(d) => setOpen(d.id)}
        empty={
          <EmptyState
            icon={IconSparkles}
            title="No drafts yet"
            description="What the model proposes appears here, to review and apply when you choose."
            action={<Button variant="primary" onClick={() => navigate(routes.build(projectId))}>Open Build</Button>}
          />
        }
      />
      {open && (
        <AIDraftDialog
          projectId={projectId}
          mode={{ kind: "new" }}
          initialDraftId={open}
          onClose={() => setOpen(null)}
          onApplied={(pipeline) => {
            setOpen(null);
            if (pipeline) navigate(routes.pipeline(projectId, pipeline));
          }}
        />
      )}
    </>
  );
}
