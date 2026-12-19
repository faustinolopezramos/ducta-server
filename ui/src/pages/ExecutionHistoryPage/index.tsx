import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { routes } from "../../utils/routes";
import { ConfirmDialog } from "../../components/ui/ConfirmDialog";
import { Button } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { PageContainer } from "../../components/ui/PageContainer";
import type { SectionHeader } from "../../components/App/SectionTabs";
import { useExecutionList, type ExecutionListFilters } from "../../api/queries";
import { useBulkCancelExecutions } from "../../api/mutations";
import type { Execution } from "../../types";
import { EmptyState } from "../../components/ui/EmptyState";
import { IconPlayerStop, IconClockHour4, IconSearch, IconArrowsLeftRight } from "@tabler/icons-react";
import { CertificateModal } from "../../components/Execution/CertificateModal";
import { QueueIndicator } from "./QueueIndicator";
import { FilterBar } from "./FilterBar";
import { useProjectList, useProjectName } from "../../hooks/useProjects";
import { isStreamType, pipelineType, type PipelineType } from "../../utils/pipelineType";
import { LogsDrawer } from "./LogsDrawer";
import { CompareDrawer } from "./CompareDrawer";
import { PipelineHealthStrip } from "./PipelineHealthStrip";
import { DataTable } from "../../components/ui/DataTable";
import {
  executionColumns,
  isActiveExecution,
  computeSweepStats,
  ExecutionRowDetail,
  type ExecutionListItem,
} from "./executionColumns";
import "./index.styles.css";

// ─────────────────────────────────────────────
// EXECUTION HISTORY PAGE — /workspace/executions
// ─────────────────────────────────────────────

const PAGE_SIZE = 50;

/** `projectId`: under a project, its runs — the filter starts there and stays editable. */
export function ExecutionHistoryPage({ projectId, header }: { projectId?: string; header?: SectionHeader } = {}) {
  const projectName = useProjectName();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get("run");
  const selectExecution = (id: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set("run", id);
    else next.delete("run");
    setSearchParams(next, { replace: true });
  };

  // `?pipeline=` — linked from a pipeline or a node — narrows to that pipeline.
  const [filters, setFilters] = useState<ExecutionListFilters>(() => ({
    ...(projectId ? { project_id: projectId } : {}),
    ...(searchParams.get("pipeline") ? { pipeline_name: searchParams.get("pipeline")! } : {}),
  }));
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set());
  const [certModal, setCertModal] = useState<{ projectId: string; runId: string } | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [compareIds, setCompareIds] = useState<string[] | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const navigate = useNavigate();

  // A new filter/search invalidates whatever page depth was reached before —
  // start the incremental load over rather than asking for e.g. 200 rows of
  // a now-different result set. Adjusted during render (not in an effect):
  // the recommended way to reset state in response to a prop/state change.
  const [prevFilters, setPrevFilters] = useState(filters);
  if (prevFilters !== filters) {
    setPrevFilters(filters);
    setLimit(PAGE_SIZE);
  }

  // The kind is the pipeline's, not the run's: filtering by it asks for its pipelines' runs.
  const { projects } = useProjectList();
  const [type, setType] = useState<PipelineType | null>(null);
  const typeOf = (ex: { project_id?: string; pipeline_name: string }) =>
    projects.find((p) => p.id === ex.project_id)?.pipelineTypes?.[ex.pipeline_name];
  const ofType = type
    ? [...new Set(
        projects
          .filter((p) => !filters.project_id || p.id === filters.project_id)
          .flatMap((p) => Object.entries(p.pipelineTypes ?? {}))
          .filter(([, t]) => pipelineType(t) === type)
          .map(([name]) => name),
      )]
    : null;
  const { data, isLoading, error } = useExecutionList({
    ...filters,
    ...(ofType && !filters.pipeline_name ? { pipeline_name: ofType.join(",") || "," } : {}),
    limit,
  });
  const executions: (Execution & { project_id?: string; node_name?: string })[] = (data?.executions ?? []).filter(
    (e: ExecutionListItem) => !type || pipelineType(typeOf(e)) === type,
  );
  // The type filter is applied here, on the rows loaded: the server's total counts every type.
  const loaded = data?.executions?.length ?? 0;
  const serverTotal = data?.total ?? loaded;
  const total = type ? executions.length : serverTotal;
  const { mutate: bulkCancel, isPending: isBulkCancelling } = useBulkCancelExecutions();

  // The page's own project scope is not a filter the user set: under a project,
  // an empty list said "no executions match these filters" with none chosen.
  const hasFilters =
    type !== null ||
    Object.entries(filters).some(([key, v]) => v && !(key === "project_id" && projectId && v === projectId));
  const sweepStats = computeSweepStats(executions);

  // Derive unique pipeline names for the filter dropdown
  const pipelineNames = Array.from(
    new Set(executions.map((e) => e.pipeline_name).filter(Boolean))
  ).sort();

  // Any execution can be checked (comparison works across statuses); only
  // the active subset is what bulk-cancel actually applies to.
  const checkedActive = executions
    .filter((e) => isActiveExecution(e) && checkedIds.has(e.id))
    .map((e) => e.id);

  const handleBulkCancel = () => {
    if (checkedActive.length === 0) return;
    bulkCancel(checkedActive, {
      onSuccess: () => {
        setCheckedIds(new Set());
        setConfirmCancel(false);
      },
    });
  };

  return (
    <PageContainer>
      <PageHeader
        title={header?.title ?? (projectId ? "Runs" : "All runs")}
        description={header?.description ?? (projectId ? undefined : "Every project's runs. Open one from its row.")}
        actions={<QueueIndicator />}
        tabs={header?.tabs}
      />

      <FilterBar
        filters={filters}
        onChange={setFilters}
        pipelines={pipelineNames}
        lockedProject={projectId}
        type={type}
        onTypeChange={setType}
      />

      {filters.pipeline_name && (
        // How long a stream was left running is not a figure to take percentiles of.
        executions.some((e) => isStreamType(typeOf(e))) ? null :
        <PipelineHealthStrip pipelineName={filters.pipeline_name} executions={executions} />
      )}

      {checkedIds.size > 0 && (
        <div className="bulk-bar" role="region" aria-label="Bulk actions">
          <span className="bulk-bar__count">{checkedIds.size} selected</span>
          {checkedActive.length > 0 && (
            <Button
              variant="danger"
              size="sm"
              onClick={() => setConfirmCancel(true)}
              disabled={isBulkCancelling}
              loading={isBulkCancelling}
              leftIcon={<IconPlayerStop size={13} />}
            >
              Cancel selected
            </Button>
          )}
          {checkedIds.size >= 2 && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setCompareIds(Array.from(checkedIds))}
              leftIcon={<IconArrowsLeftRight size={13} />}
            >
              Compare
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => setCheckedIds(new Set())}>
            Clear
          </Button>
        </div>
      )}

      {/* Loading and error render inside the table: the filter bar stays put
          and the rows become skeletons, instead of the whole view being
          replaced by a centred "Loading…" that jumps when data lands. */}
      <DataTable<ExecutionListItem>
        columns={executionColumns(
          (projectId, runId) => setCertModal({ projectId, runId }),
          (id) => setExpandedId((prev) => (prev === id ? null : id)),
          expandedId,
          sweepStats,
          { showProject: !projectId, projectName, typeOf },
        )}
        rows={executions}
        rowKey={(ex) => ex.id}
        minWidth={720}
        stickyHeader
        loading={isLoading}
        error={error ? "Could not load the runs." : undefined}
        onRowClick={(ex) =>
          // One destination per run: its page (a CLI run's record is its certificate).
          // Without a project there is no page to open, so the logs drawer stays.
          ex.project_id
            ? navigate(routes.runOrCertificate(ex.project_id, ex))
            : selectExecution(selectedId === ex.id ? null : ex.id)
        }
        isRowSelected={(ex) => selectedId === ex.id}
        rowClassName={(ex) =>
          ex.status === "failed"
            ? "tui-table__row--accent-danger"
            : ex.status === "running"
            ? "tui-table__row--accent-info"
            : undefined
        }
        expandedRowKey={expandedId}
        renderRowDetail={(ex) => <ExecutionRowDetail execution={ex} sweepStats={sweepStats} />}
        // Any execution can be checked — comparison works across statuses;
        // bulk-cancel simply ignores non-active ones (see checkedActive).
        selection={{
          selected: checkedIds,
          onChange: setCheckedIds,
          isSelectable: () => true,
        }}
        empty={
          <EmptyState
            icon={hasFilters ? IconSearch : IconClockHour4}
            title={hasFilters ? "No runs match these filters" : "No runs yet"}
            description={
              hasFilters
                ? "Clear the filters above to see every run."
                : "Run a pipeline from its page, or with ducta start, to see it here."
            }
          />
        }
      />

      {!isLoading && executions.length > 0 && (
        <div
          className="execution-history-page__s1"
        >
          <span>
            {type
              ? `Showing ${executions.length} ${type} run${executions.length === 1 ? "" : "s"} among the ${loaded} latest`
              : `Showing ${executions.length} of ${total}`}
          </span>
          {loaded < serverTotal && (
            <Button variant="ghost" size="sm" onClick={() => setLimit((n) => n + PAGE_SIZE)}>
              Load more
            </Button>
          )}
        </div>
      )}

      {selectedId && (
        <LogsDrawer executionId={selectedId} onClose={() => selectExecution(null)} />
      )}

      {compareIds && (
        <CompareDrawer
          executions={executions.filter((e) => compareIds.includes(e.id))}
          onClose={() => setCompareIds(null)}
        />
      )}

      <ConfirmDialog
        open={confirmCancel}
        title={`Cancel ${checkedActive.length} run${checkedActive.length === 1 ? "" : "s"}?`}
        description="Each stops where it is. What a node already wrote stays; nothing after it runs."
        tone="danger"
        confirmLabel="Cancel runs"
        cancelLabel="Keep running"
        pending={isBulkCancelling}
        onConfirm={handleBulkCancel}
        onCancel={() => setConfirmCancel(false)}
      />

      {certModal && (
        <CertificateModal
          key={certModal.runId}
          projectId={certModal.projectId}
          runId={certModal.runId}
          onClose={() => setCertModal(null)}
        />
      )}
    </PageContainer>
  );
}
