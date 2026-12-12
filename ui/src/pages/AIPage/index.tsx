import { useEffect, useState, type ComponentType, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  IconBook2,
  IconBrain,
  IconDatabaseImport,
  IconFileDescription,
  IconListSearch,
  IconSparkles,
  IconTarget,
  IconTopologyStar3,
} from "@tabler/icons-react";
import { Button, EmptyState, PageContainer, PageHeader } from "../../components/ui";
import { Tabs } from "../../components/ui/Tabs";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { AIDraftDialog, draftLabel, type AIDraftMode } from "../../components/AI/AIDraftDialog";
import { useAIDrafts, useAISettings, type AIDraftSummary } from "../../api/aiApi";
import { useServerProjectPipelines } from "../../api/queries";
import { useSources } from "../../api/sourcesApi";
import { formatRelative } from "../../utils/timeLabels";
import { routes, type AITab } from "../../utils/routes";
import { AskPage } from "../AskPage";
import { AISettings } from "../ProjectSettingsPage/AISettings";
import { IntentEditor } from "./IntentEditor";
import "./ai.css";

const TABS: { id: AITab; label: string }[] = [
  { id: "build", label: "Create" },
  { id: "drafts", label: "Drafts" },
  { id: "ask", label: "Ask" },
  { id: "settings", label: "Settings" },
];

/** What the new-project wizard asked to start with (`?start=`). */
export type AIStart = "goal" | "ml" | "source" | "intent";

/** The request the model gets for a model to train, from the person's own words. */
export function mlRequest(goal: string): string {
  const g = goal.trim();
  return [
    g || "Train a model.",
    "Design it end to end: the features it needs (from the catalog's data, through bronze, silver and gold if they",
    "are missing), then an ML pipeline (type: ml) with feature engineering, training against a simple baseline and",
    "evaluation, with the split and hyperparameters declared in the pipeline.",
  ].join(" ");
}

/**
 * AI — one place for everything the model does in a project: design pipelines
 * (and models) from a goal, from data or from an intent; its drafts; questions
 * about the business (Ask); and the provider's settings. Fixing a node or
 * reviewing a pipeline stays where that node or pipeline is.
 */
export function AIPage() {
  const { projectId = "", tab: raw } = useParams<{ projectId: string; tab?: string }>();
  const navigate = useNavigate();
  const tab = raw as AITab;
  if (!TABS.some((t) => t.id === tab)) return <Navigate to={routes.ai(projectId)} replace />;

  const tabs = (
    <Tabs items={TABS} value={tab} onChange={(id) => navigate(routes.ai(projectId, id))} label="AI" />
  );
  if (tab === "ask") return <AskPage header={{ title: "AI", tabs }} />;

  return (
    <PageContainer>
      <PageHeader title="AI" tabs={tabs} />
      {tab === "build" && <BuildTab projectId={projectId} />}
      {tab === "drafts" && <DraftsTab projectId={projectId} />}
      {tab === "settings" && <AISettings projectId={projectId} />}
    </PageContainer>
  );
}

// ── Build ───────────────────────────────────────────────────────────────────

function Action({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: ComponentType<any>;
  title: string;
  children: ReactNode;
  action: ReactNode;
}) {
  return (
    <li className="ai-action">
      <span className="ai-action__icon" aria-hidden="true">
        <Icon size={20} stroke={1.6} />
      </span>
      <div className="ai-action__body">
        <h3>{title}</h3>
        <p>{children}</p>
      </div>
      <div className="ai-action__cta">{action}</div>
    </li>
  );
}

function BuildTab({ projectId }: { projectId: string }) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const start = params.get("start") as AIStart | null;
  // Arriving from the new-project wizard (`?start=`): open what it asked for.
  const [dialog, setDialog] = useState<AIDraftMode | null>(() => {
    const goal = params.get("goal") ?? "";
    if (start === "ml") return { kind: "new", scale: "several", request: mlRequest(goal) };
    return null;
  });
  const [writingIntent, setWritingIntent] = useState(start === "intent");
  const { data: settings } = useAISettings();
  const { data: pipelinesData } = useServerProjectPipelines(projectId);
  const pipelines = Object.keys(pipelinesData?.pipelines ?? {}).sort();
  const [reviewOf, setReviewOf] = useState("");
  const { data: sources = [] } = useSources(projectId);
  const ready = Boolean(settings?.configured && settings.model);

  // Once opened, the request leaves the address: Back and reload do not open it again.
  useEffect(() => {
    // A goal is built in Build, the one place that carries it to a checked result.
    if (start === "goal") navigate(routes.build(projectId, undefined, { want: params.get("goal") }), { replace: true });
    else if (start && start !== "source") setParams({}, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the arrival matters
  }, []);

  const fromSource = (name: string) =>
    setDialog({
      kind: "new",
      scale: "several",
      request: `Build the pipelines for the data in the source "${name}": land it in bronze, clean and conform it in silver, and aggregate it in gold for its main uses.`,
    });

  return (
    <div className="ai-hub">
      {!ready && (
        <div role="status" className="ai-hub__notice">
          No AI model is configured yet.{" "}
          <Link to={routes.ai(projectId, "settings")}>Choose a provider and model</Link> to start.
        </div>
      )}

      {start === "source" && (
        <section className="ai-hub__start" aria-label="Start from your data">
          <h2>Start from your data</h2>
          {sources.length === 0 ? (
            <p>
              Add a spreadsheet or connect a database first; the model then designs the pipelines that land, clean
              and shape it.
            </p>
          ) : (
            <ul className="ai-hub__sources">
              {sources.map((s) => (
                <li key={s.id}>
                  <span>{s.name}</span>
                  <Button size="sm" variant="primary" disabled={!ready} onClick={() => fromSource(s.name)}>
                    Design pipelines from it
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <Link className="tui-btn tui-btn--secondary tui-btn--sm" to={routes.data(projectId, "sources", { add: "new" })}>
            <span className="tui-btn__content"><span className="tui-btn__label">Add data</span></span>
          </Link>
        </section>
      )}

      <h2 className="ai-hub__heading">Create</h2>
      <ul className="ai-actions-list">
        <Action
          icon={IconTopologyStar3}
          title="Build a result from a goal"
          action={<Button variant="primary" onClick={() => navigate(routes.build(projectId))}>Open Build</Button>}
        >
          Say the result you want in your words. Build shows it on your real data, proposes the pipelines and steps,
          runs them and checks the result. You approve each step.
        </Action>
        <Action
          icon={IconBrain}
          title="Train an ML model"
          action={<Button disabled={!ready} onClick={() => setDialog({ kind: "new", scale: "several", request: mlRequest("Train a model to predict ") })}>Describe the model</Button>}
        >
          Say what to predict and from what. The model designs the features, an ML pipeline with training against a
          baseline and evaluation, and declares the split and hyperparameters in the pipeline.
        </Action>
        <Action
          icon={IconDatabaseImport}
          title="Start from your data"
          action={<Button onClick={() => setParams({ start: "source" })}>Choose data</Button>}
        >
          Pick a file or database the project already has, or add one, and let the model design the pipelines that
          land, clean and shape it.
        </Action>
        <Action
          icon={IconTarget}
          title="Start from an intent"
          action={
            <div className="ai-action__pair">
              <Button disabled={!ready} onClick={() => setDialog({ kind: "new", scale: "one" })}>Draft with AI</Button>
              <Button variant="ghost" onClick={() => setWritingIntent(true)}>Write it</Button>
            </div>
          }
        >
          Declare what one dataset must be: its grain, columns, rules and examples. The model writes its code and
          Ducta proves it against the examples, with no model.
        </Action>
      </ul>

      <h2 className="ai-hub__heading">Improve</h2>
      <ul className="ai-actions-list">
        <Action
          icon={IconFileDescription}
          title="Document the project"
          action={<Button disabled={!ready} onClick={() => setDialog({ kind: "docs" })}>Write descriptions</Button>}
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
              <Button disabled={!reviewOf} onClick={() => navigate(routes.pipeline(projectId, reviewOf, { review: "1" }))}>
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

      {dialog && (
        <AIDraftDialog
          projectId={projectId}
          mode={dialog}
          onClose={() => setDialog(null)}
          onApplied={(pipeline) => {
            setDialog(null);
            if (pipeline) navigate(routes.pipeline(projectId, pipeline));
          }}
        />
      )}
      {writingIntent && (
        <IntentEditor
          projectId={projectId}
          onClose={() => setWritingIntent(false)}
          onCreated={(name) => {
            setWritingIntent(false);
            setDialog({ kind: "intent", intent: name, env: "dev" });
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
            action={<Button variant="primary" onClick={() => navigate(routes.ai(projectId, "build"))}>Create with AI</Button>}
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
