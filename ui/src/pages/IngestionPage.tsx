import { statusLabel } from "../components/ui/statusMeta";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { PageHeader } from "../components/ui/PageHeader";
import { PageContainer } from "../components/ui/PageContainer";
import type { SectionHeader } from "../components/App/SectionTabs";
import { Button } from "../components/ui/Button";
import { ActionButton } from "../components/ui/ActionButton";
import { EmptyState } from "../components/ui/EmptyState";
import { Panel } from "../components/ui/Panel";
import { Skeleton } from "../components/ui/Skeleton";
import {
  useConnections,
  useDeleteConnection,
  useRetestConnection,
  useConnectionUsage,
  type ConnectionInfo,
} from "../api/ingestionApi";
import { ConnectionModal } from "../components/Ingestion/ConnectionModal";
import { UseInPipelineModal } from "../components/Ingestion/UseInPipelineModal";
import { toastStore } from "../hooks/useModalStack";
import {
  IconPlus,
  IconTrash,
  IconRefresh,
  IconHistory,
  IconChevronDown,
  IconChevronRight,
  IconPencil,
  IconTopologyStar3,
  IconDatabaseImport,
  IconAlertTriangle,
  IconCircleCheck,
  IconCircleX,
} from "@tabler/icons-react";
import { routes } from "../utils/routes";
import "./IngestionPage.styles.css";

interface TestState {
  ok: boolean;
  at: number;
}

function TestChip({ state }: { state?: TestState }) {
  if (!state) return null;
  const color = state.ok ? "var(--success)" : "var(--danger)";
  const Icon = state.ok ? IconCircleCheck : IconCircleX;
  return (
    <span
      title={`Last test ${state.ok ? "succeeded" : "failed"} at ${new Date(state.at).toLocaleTimeString("en")}`}
      className="ingestion-page__s12" style={{ background: `color-mix(in srgb, ${color} 14%, transparent)`, color }}
      >
      <Icon size={11} />
      {state.ok ? "OK" : "Failed"}
    </span>
  );
}

function ConnectionUsagePanel({ name }: { name: string }) {
  const navigate = useNavigate();
  const usage = useConnectionUsage(name, true);

  if (usage.isLoading) {
    return (
      <div className="ingestion-page__s1">
        <Skeleton variant="text" width="70%" />
      </div>
    );
  }
  if (!usage.data || usage.data.pipelines.length === 0) {
    return (
      <p className="ingestion-page__s2">
        No pipeline node source was found referencing this connection name.
      </p>
    );
  }
  if (usage.data.executions.length === 0) {
    return (
      <p className="ingestion-page__s2">
        Referenced by pipeline(s) {usage.data.pipelines.join(", ")}, but no executions recorded yet.
      </p>
    );
  }
  return (
    <div className="ingestion-page__s3">
      {usage.data.executions.map((e) => (
        <button
          key={e.execution_id}
          onClick={() =>
            e.project_id && navigate(routes.pipeline(e.project_id, e.pipeline_name))
          }
          className="ingestion-page__s13" style={{ cursor: e.project_id ? "pointer" : "default" }}
        >
          <span>{e.pipeline_name}</span>
          <span>{statusLabel(e.status)}</span>
        </button>
      ))}
    </div>
  );
}

function ConnectionRow({
  connection,
  testState,
  onTested,
  onEdit,
  onUseInPipeline,
}: {
  connection: ConnectionInfo;
  testState?: TestState;
  onTested: (name: string, ok: boolean) => void;
  onEdit: () => void;
  onUseInPipeline: () => void;
}) {
  const del = useDeleteConnection();
  const retest = useRetestConnection();
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="ingestion-page__s11">
      <div className="ingestion-page__s4">
        <div className="ingestion-page__s5">
          <div className="ingestion-page__s6">
            <span className="ingestion-page__s7">{connection.name}</span>
            <TestChip state={testState} />
          </div>
          <div className="ingestion-page__s8">
            {connection.type} · {connection.host}:{connection.port} · {connection.database}
            {connection.description ? ` — ${connection.description}` : ""}
          </div>
        </div>
        <div className="ingestion-page__s9">
          <Button
            variant="secondary"
            size="sm"
            onClick={onUseInPipeline}
            leftIcon={<IconTopologyStar3 size={14} />}
            title="Create a declarative ingestion node from this connection"
          >
            Use in pipeline
          </Button>
          <ActionButton
            variant="ghost"
            size="sm"
            leftIcon={<IconRefresh size={14} />}
            onAction={async () => {
              const r = await retest.mutateAsync(connection.name);
              onTested(connection.name, r.ok);
              toastStore.getState().show(r.message, r.ok ? "success" : "info");
            }}
            errorMessage="Retest failed"
          >
            Retest
          </ActionButton>
          <Button variant="ghost" size="sm" onClick={onEdit} leftIcon={<IconPencil size={14} />}>
            Edit
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setExpanded((v) => !v)}
            leftIcon={expanded ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
          >
            <IconHistory size={13} className="u-mr-1" />
            Executions
          </Button>
          <ActionButton
            variant="ghost"
            size="sm"
            leftIcon={<IconTrash size={14} />}
            confirm={{
              title: `Delete connection ${connection.name}?`,
              description:
                "Any ingestion node referencing it will fail until the connection is recreated with the same name.",
              tone: "danger",
              confirmLabel: "Delete connection",
            }}
            onAction={() => del.mutateAsync(connection.name)}
            successMessage="Connection deleted"
            errorMessage="Could not delete connection"
          >
            Delete
          </ActionButton>
        </div>
      </div>
      {expanded && <ConnectionUsagePanel name={connection.name} />}
    </div>
  );
}

export default function IngestionPage({ header }: { header?: SectionHeader } = {}) {
  const { data, isLoading, isError, refetch } = useConnections();
  const connections = data?.connections ?? [];
  const [modal, setModal] = useState<
    | { kind: "create" }
    | { kind: "edit"; connection: ConnectionInfo }
    | { kind: "use"; connection: ConnectionInfo }
    | null
  >(null);
  const [testStates, setTestStates] = useState<Record<string, TestState>>({});

  const recordTest = (name: string, ok: boolean) =>
    setTestStates((s) => ({ ...s, [name]: { ok, at: Date.now() } }));

  return (
    <PageContainer>
      <PageHeader
        title={header?.title ?? "Ingestion connections"}
        description={header?.description ?? "The databases declarative ingestion nodes read from. A project's own sources and connections are in its Data section."}
        tabs={header?.tabs}
        // With no connections the empty state carries the one "New connection".
        actions={
          connections.length > 0 && (
            <Button
              variant="primary"
              size="sm"
              onClick={() => setModal({ kind: "create" })}
              leftIcon={<IconPlus size={15} />}
            >
              New connection
            </Button>
          )
        }
      />

      <Panel>

        {isLoading && (
          <div className="ingestion-page__s10">
            <Skeleton variant="block" height="48px" />
            <Skeleton variant="block" height="48px" />
          </div>
        )}

        {/* A failed fetch must not read as "you have nothing configured yet" —
            it used to fall straight through to the empty state below. */}
        {!isLoading && isError && (
          <EmptyState
            icon={IconAlertTriangle}
            title="Could not load connections"
            description="Check that the API is reachable and try again."
            action={
              <Button variant="ghost" size="sm" onClick={() => refetch()}>
                Refresh
              </Button>
            }
          />
        )}

        {!isLoading && !isError && connections.length === 0 && (
          <EmptyState
            icon={IconDatabaseImport}
            title="No connections yet"
            description="Register a database connection, then create declarative ingestion nodes from it. No Python needed."
            action={
              <Button variant="primary" size="sm" onClick={() => setModal({ kind: "create" })} leftIcon={<IconPlus size={15} />}>
                New connection
              </Button>
            }
          />
        )}

        {connections.map((c) => (
          <ConnectionRow
            key={c.name}
            connection={c}
            testState={testStates[c.name]}
            onTested={recordTest}
            onEdit={() => setModal({ kind: "edit", connection: c })}
            onUseInPipeline={() => setModal({ kind: "use", connection: c })}
          />
        ))}
      </Panel>

      {modal?.kind === "create" && (
        <ConnectionModal
          onClose={() => setModal(null)}
          onSaved={(r) => {
            if (r.tested && r.ok != null) recordTest(r.name, r.ok);
          }}
        />
      )}
      {modal?.kind === "edit" && (
        <ConnectionModal
          existing={modal.connection}
          onClose={() => setModal(null)}
          onSaved={(r) => {
            if (r.tested && r.ok != null) recordTest(r.name, r.ok);
          }}
        />
      )}
      {modal?.kind === "use" && (
        <UseInPipelineModal connectionName={modal.connection.name} onClose={() => setModal(null)} />
      )}
    </PageContainer>
  );
}
