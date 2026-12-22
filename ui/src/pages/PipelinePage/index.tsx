import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type React from "react";
import { useParams } from "react-router-dom";
import {
  ContractList,
  DagCanvas,
  DatasetFocus,
  HUDToolbar,
  LensTabs,
  NodeFocus,
  ConnectionModal,
} from "../../components/Pipeline";
import { useDatasetPreview, useMlPlan } from "../../api/queries";
import { StreamStartCheck } from "../../components/Execution/StreamStartCheck";
import { NodeCodePane } from "../../components/Pipeline/NodeCodePane";
import { externalEnds } from "./canvasExternals";
import { RunNodeConfirm } from "./RunNodeConfirm";
import { PipelineExplorer } from "../../components/Explorer/PipelineExplorer";
import { ResizeHandle } from "../../components/ui/ResizeHandle";
import { useUIStore } from "../../store/uiStore";
import { useLogsStore } from "../../store/logsStore";
import { ExecutionControls } from "../../components/Execution";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { AIDraftDialog } from "../../components/AI/AIDraftDialog";
import { PipelineReview } from "../../components/AI/PipelineReview";
import { IconFolderOff, IconSitemap, IconCircleDotted } from "@tabler/icons-react";
import { colors } from "../../theme/tokens";
import { lensEdgeClass } from "../../utils/lineage";
import { PipelineSourceEditor } from "../../components/Pipeline/PipelineSourceEditor";
import { nodesWithProblems } from "../../store/problemsStore";
import { BreakpointBanner } from "../../components/Pipeline/BreakpointBanner";
import { DebugPanel } from "../../components/Debug/DebugPanel";
import { PipelineDock } from "./PipelineDock";
import { PipelineDialogs } from "./PipelineDialogs";
import { useCanvasEditing } from "./useCanvasEditing";
import { proposalFor } from "./canvasEdits";
import { useDebugger, useGovernance, useStaleness } from "../../api/queries";
import { ProjectConfigErrors } from "../../components/Problems/ProjectConfigErrors";
import { AddNodeForm } from "./AddNodeForm";
import { LogsStatusBar } from "./LogsStatusBar";
import { mergedHyperparams } from "../../components/Execution/RunOptionsDialog";
import { runProgress } from "../../utils/runProgress";
import { PipelineTopBar, type RunOption } from "./PipelineTopBar";
import { CanvasFilterBar } from "../../components/Pipeline/CanvasFilterBar";
import { PIPELINE_FIT_MIN_ZOOM } from "../../components/Pipeline/canvasFit";
import { CANVAS_COMPACT_AT, resolveDensity } from "../../utils/graphDensity";
import { usePipelineKeyboardShortcuts } from "./useKeyboardShortcuts";
import { usePipelineEditing } from "./usePipelineEditing";
import { usePipelineGraph } from "./usePipelineGraph";
import { usePipelineRun } from "./usePipelineRun";
import { usePipelineStreaming } from "./usePipelineStreaming";
import { useCanvasFilter, useCanvasGroups } from "./useCanvasView";
import { usePipelineAIActions } from "./usePipelineAIActions";
import { useAddNodeSuggestions, useCommentCounts } from "./useAddNodeSuggestions";
import { usePipelineView } from "./usePipelineView";
import { usePipelineProblems } from "./usePipelineProblems";
import { useAddNodeFlow } from "./useAddNodeFlow";
import { routes } from "../../utils/routes";
import { useExtractDialogs } from "./useExtractDialogs";
import { GROUP_PREFIX } from "../../components/Pipeline/canvasGroups";
import { envKind } from "../../components/Shell/envKind";
import "./index.styles.css";

/** Panel size bounds (px). */
const EXPLORER = { min: 180, max: 420, initial: 240 };
const INSPECTOR = { min: 300, max: 640, initial: 400 };
const CODE = { min: 320, max: 1100, initial: 560 };
/** Past this many nodes the minimap is shown without being asked for. */
const MINIMAP_AUTO_NODES = 15;

export function PipelinePage() {
  const { projectId, pipelineId } = useParams<{ projectId: string; pipelineId: string }>();
  const {
    navigate,
    lens, setLens, orientation, setOrientation, toggleOrientation,
    requestedScope, setScope,
    selection, selectedNodeId, selectedDatasetName,
    selectNodeById, selectDatasetByName, setSelection, clearSelection,
    showOnCanvas, focusDatasetOnCanvas, openPipeline,
    codeOpen, openCode, closeCode,
    onViewportReady, centerOnNode, fitCanvas, zoomIn, zoomOut, resetZoom,
  } = usePipelineView(projectId);
  const {
    explorerOpen, explorerWidth, setExplorerWidth,
    inspectorWidth, setInspectorWidth,
    codePaneWidth, setCodePaneWidth,
    bottomPanelHeight, setBottomPanelHeight,
    zenMode,
  } = useUIStore();
  const [inspectorHidden, setInspectorHidden] = useState(false);
  const {
    currentProject, projectsLoading, currentPipeline, pipelineNodes,
    pipelinesData, pipelinesError, rawPipelineSpec, existingNodeNames,
    datasetMap, datasetByName, datasetsLoading,
    hasChain, upstream, chainStrip, scope, drawnPipelines,
    schemaById, schemasLoading, executionStates, nodeStates,
    dagItems, itemById, isOnCanvas, parentsMap, lineage, navMaps, neighbours,
    listOrder, contractRows, strata,
  } = usePipelineGraph({ projectId, pipelineId, requestedScope, selectedNodeId });
  const {
    activeEnv, showToast,
    activeExecutionId, setActiveExecutionId, runningNodeId, execStatus, setExecStatus, isExecuting,
    logsOpen, setLogsOpen, chainStatus, lastRun, lastServedRun,
    handleRunNode, handleExecute, handleCancel, runScoped, runSample, sample, breakpoint, clearBreakpoint,
    runDebug, debugRun, clearDebugRun, runWithBreakpoint, runWithOptions,
  } = usePipelineRun({ projectId, pipelineId, itemById });
  // What each ML node is given; a pipeline without ML answers with no nodes.
  const focusedPipeline =
    (selectedNodeId ? itemById.get(selectedNodeId)?.pipeline : undefined) ?? pipelineId ?? "";
  const { data: mlPlan } = useMlPlan(projectId ?? "", focusedPipeline, activeEnv);
  const {
    addNodeOpen, setAddNodeOpen,
    blocker,
  } = usePipelineEditing();

  /** Back to the graph, on the node the code belongs to. */
  const showInGraph = useCallback(
    (id: string) => {
      if (lens !== "flow") setLens("flow");
      selectNodeById(id);
      setTimeout(() => centerOnNode(id), 60);
    },
    [lens, setLens, selectNodeById, centerOnNode],
  );
  // ── Problems: validated on open, after saves, and as the YAML is typed; preflight (⌘⇧V) ──
  const {
    problems, isChecking, validateDraft,
    bottomPanelTab, setBottomPanelTab, yamlReveal,
    counts, runPreflight, openProblem, fixProblem,
  } = usePipelineProblems({
    projectId, pipelineId, commitSha: pipelinesData?.commit_sha, activeEnv, showToast, setLogsOpen,
    itemById, openCode, selectNodeById, setLens, navigate,
  });
  const { fixWithAI, aiFixDialog, reviewOpen, setReviewOpen, extendRequest, setExtendRequest, aiActions } =
    usePipelineAIActions({ projectId, pipelineId, problems });

  // ── Freshness and validation, drawn on each node ──
  const { data: staleness } = useStaleness(projectId ?? "", activeEnv);
  const freshness = useMemo(
    () => Object.fromEntries((staleness ?? []).map((f) => [f.node, f.state])) as Record<string, "fresh" | "stale" | "never">,
    [staleness],
  );
  const staleHere = useMemo(
    () => (staleness ?? []).filter((f) => f.pipeline === pipelineId && f.state !== "fresh").map((f) => f.node),
    [staleness, pipelineId],
  );
  const designStates = useMemo(() => nodesWithProblems(problems), [problems]);
  const selectedInThisPipeline =
    selectedNodeId && (itemById.get(selectedNodeId)?.pipeline ?? pipelineId) === pipelineId ? selectedNodeId : null;
  const { data: debuggerInfo } = useDebugger(projectId ?? "");
  const { data: governance } = useGovernance(projectId ?? "");
  const runBlocked =
    governance && !governance.can_run_protected && governance.protected_environments.includes(activeEnv ?? "")
      ? `${activeEnv} is protected: running there takes an operator (${governance.permission})`
      : null;
  // Production: every run is confirmed by typing the pipeline's name.
  const [confirmRun, setConfirmRun] = useState<null | (() => void)>(null);
  /** The node a confirmed run is limited to; null for the pipeline. */
  const [confirmNode, setConfirmNode] = useState<string | null>(null);
  const guard = (fn: () => void, node: string | null = null) => () => {
    if (envKind(activeEnv) !== "prod") return fn();
    setConfirmNode(node);
    setConfirmRun(() => fn);
  };
  // One node runs in the environment as much as the pipeline does: R, the
  // panel's Run node and the code pane's all take the same confirmation.
  const runNode = (node: { id: string; name?: string }) => guard(() => handleRunNode(node), node.name ?? node.id)();
  // R asks first: beside the node outside production, typed in it.
  const [pendingRun, setPendingRun] = useState<{ id: string; name?: string } | null>(null);
  const askRunNode = (node: { id: string; name?: string }) =>
    envKind(activeEnv) === "prod" ? runNode(node) : setPendingRun(node);
  const canvasAreaRef = useRef<HTMLDivElement>(null);
  const [runOptionsOpen, setRunOptionsOpen] = useState(false);

  const runOptionsRaw: RunOption[] = [
    {
      label: `Run only what changed (${staleHere.length})`,
      hint: staleHere.length ? "Stale or never run since the last good run" : "Nothing changed since the last good run",
      disabled: staleHere.length === 0,
      onSelect: () => runScoped("stale"),
    },
    {
      label: selectedInThisPipeline ? `Run from ${selectedInThisPipeline}` : "Run from the selected node",
      hint: "It and everything downstream of it",
      disabled: !selectedInThisPipeline,
      onSelect: () => selectedInThisPipeline && runScoped("from", [selectedInThisPipeline]),
    },
    ...(debuggerInfo?.available
      ? [{
          label: selectedInThisPipeline ? `Debug ${selectedInThisPipeline}` : "Debug the pipeline",
          hint: "Waits for your IDE to attach; its breakpoints stop the run",
          onSelect: () => runDebug(selectedInThisPipeline ?? null),
        }]
      : []),
    {
      label: selectedInThisPipeline ? `Run, pausing after ${selectedInThisPipeline} ⏸` : "Run, pausing after the selected node ⏸",
      hint: "The run pauses after it: inspect its output, then continue the same run",
      disabled: !selectedInThisPipeline,
      onSelect: () => selectedInThisPipeline && runWithBreakpoint(selectedInThisPipeline),
    },
  ];

  const runOptions: RunOption[] = [
    { label: "Run with options…", hint: "Scope, dates, parameters, sample, breakpoint", onSelect: () => setRunOptionsOpen(true) },
    ...(upstream.length
      ? [{
          label: "Reuse upstream if up to date",
          hint: `Skips the ones of ${upstream.map((u) => u.pipeline).join(", ")} whose data is current`,
          onSelect: guard(() => runWithOptions({ scope: "pipeline", node: null, dryRun: false, reuseUpstream: true })),
        }]
      : []),
    ...runOptionsRaw.map((o) => ({ ...o, onSelect: guard(o.onSelect) })),
  ];

  // ── Groups: a namespace collapsed into one box ──
  const { collapsedGroups, setCollapsedGroups, canvasGroups, toggleGroup, canvasItems, canvasStates } =
    useCanvasGroups({ dagItems, nodeStates });
  // Detailed while every input and output fits on the canvas; compact past
  // CANVAS_COMPACT_AT nodes, unless the viewer chose (View menu).
  const graphDensity = useUIStore((s) => s.graphDensity);
  const setGraphDensity = useUIStore((s) => s.setGraphDensity);
  const canvasDensity = resolveDensity(graphDensity, dagItems.length, CANVAS_COMPACT_AT);

  // A streaming (or hybrid) run, and a stream's plan before it starts.
  const {
    streamHistory, ownNodeNames, streamStates, streamError, runStreamSummary, isStreamPipeline, isPlainStream,
    streamPlan, refetchStreamPlan, streamPlanChecking, startCheck, setStartCheck, startStream,
    restartStreamingNode, streamNodeStatus, streamPlanNode, streamPipelineStatus,
  } = usePipelineStreaming({
    projectId, pipelineId, activeEnv, activeExecutionId, isExecuting, lastRun, rawPipelineSpec,
    pipelineNodes, selectedNodeId, schemaById, handleExecute,
  });

  const progress = useMemo(
    () =>
      runProgress({
        nodes: pipelineNodes, states: executionStates, streams: streamStates, upstream,
        finished: execStatus === "success" || execStatus === "completed",
      }),
    [pipelineNodes, executionStates, streamStates, upstream, execStatus],
  );

  // A stream node reports through its query: once the run ended well, it did its part.
  const runSucceeded = execStatus === "success" || execStatus === "completed";
  const shownStates = useMemo(() => {
    if (!runSucceeded) return canvasStates;
    const out = { ...canvasStates };
    for (const n of pipelineNodes) if (n.kind === "stream" && !out[n.id]) out[n.id] = "success";
    return out;
  }, [canvasStates, pipelineNodes, runSucceeded]);

  // The log panel's node list: the same, with what each running or failed query says of itself.
  const logStates = useMemo(() => {
    const out: Record<string, string> = { ...executionStates };
    for (const n of pipelineNodes) {
      const query = streamStates[n.name ?? n.id]?.state;
      if (query) out[n.id] = query;
      else if (runSucceeded && n.kind === "stream" && !out[n.id]) out[n.id] = "success";
    }
    return out;
  }, [executionStates, pipelineNodes, streamStates, runSucceeded]);

  // Opening the bottom panel halves the canvas: frame the graph in what is left of it.
  const dockWasOpen = useRef(logsOpen);
  useEffect(() => {
    if (dockWasOpen.current === logsOpen) return;
    dockWasOpen.current = logsOpen;
    if (lens !== "flow") return;
    const timer = setTimeout(() => fitCanvas(), 80);
    return () => clearTimeout(timer);
  }, [logsOpen, lens, fitCanvas]);

  // A run that fails shows where: its node comes into view, unless the reader chose another.
  const failedNode = isExecuting
    ? undefined
    : pipelineNodes.find((n) => ["failed", "error"].includes(logStates[n.id] ?? ""))?.id;
  useEffect(() => {
    if (!failedNode || selectedNodeId || lens !== "flow") return;
    // After the panel's own reframing (80 ms, then its move).
    const timer = setTimeout(() => centerOnNode(failedNode), 400);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per failure, not per selection
  }, [failedNode, logsOpen]);

  // ── Find on the canvas (`/`) ──
  const { canvasFilter, setCanvasFilter, filterInputRef, highlight, canvasHighlight, presentLayers } =
    useCanvasFilter({ dagItems, canvasItems, collapsedGroups, designStates, freshness, nodeStates });

  // ── Canvas edits: small ops on the pipeline file, undoable ──
  const editing = useCanvasEditing({
    projectId, pipelineId, version: pipelinesData?.commit_sha, itemById, parentsMap,
  });
  // What Add node suggests: functions no node runs yet, and the catalog.
  const { codeIndex, projectDatasets, allTemplates, unboundFunctions, writtenElsewhere, datasetNames } =
    useAddNodeSuggestions(projectId, pipelineId);
  const commentCounts = useCommentCounts(projectId);
  const { subDialog, extractDialog, openTemplate, openSubpipeline } = useExtractDialogs(
    projectId,
    pipelineId,
    pipelineNodes.map((n: { id: string }) => n.id),
  );
  // The selected dataset as last written: when, and its columns (one row is enough).
  const { data: datasetPreview } = useDatasetPreview(projectId ?? "", selectedDatasetName, activeEnv, 1);
  /** Each dataset's path in the active environment, as this pipeline's schema resolved it. */
  const resolvedPaths = useMemo(() => {
    const out = new Map<string, string>();
    for (const schema of schemaById.values()) {
      for (const io of [...(schema.inputs ?? []), ...(schema.outputs ?? [])]) {
        if (io.resolved_path && !out.has(io.name)) out.set(io.name, io.resolved_path);
      }
    }
    return out;
  }, [schemaById]);
  // A pipeline drawn alone shows what it reads from, and writes for, the rest
  // of the project on its border; a chain already draws those between bands.
  const externals = useMemo(
    () => (scope === "chain" ? [] : externalEnds(canvasItems, projectDatasets?.datasets ?? [], pipelineId ?? "")),
    [scope, canvasItems, projectDatasets, pipelineId],
  );
  // Add node (from the form, or a dataset or function dropped from the explorer) and
  // an edge drawn between two nodes.
  const {
    addNodeInitial, setAddNodeInitial, startable, addNodeError, setAddNodeError,
    onCanvasDragOver, onCanvasDrop, handleAddNode,
    pendingConnection, setPendingConnection, handleConnectNodes,
  } = useAddNodeFlow({ editing, itemById, codeIndex, datasetNames, setAddNodeOpen, selectNodeById });

  const toggleCode = useCallback(() => {
    if (codeOpen && selectedNodeId) {
      closeCode();
      showInGraph(selectedNodeId);
    } else if (selectedNodeId) {
      openCode(selectedNodeId);
    }
  }, [codeOpen, selectedNodeId, closeCode, showInGraph, openCode]);

  const [showMinimap, setShowMinimap] = useState(false);
  usePipelineKeyboardShortcuts({
    isCodeEditorOpen: false, addNodeOpen,
    lens, orientation, onToggleOrientation: toggleOrientation,
    selectedNodeId, setSelectedNodeId: selectNodeById, pipelineNodes: dagItems, listOrder,
    navMaps, parentsMap, isExecuting, runningNodeId, handleRunNode: askRunNode,
    centerOnNode, fitCanvas,
    onOpenCode: openCode,
    onToggleCode: toggleCode,
    onToggleInspector: () => setInspectorHidden((v) => !v),
    onValidate: runPreflight,
    onUndo: editing.undo,
    onRedo: editing.redo,
    onFocusSearch: () => filterInputRef.current?.focus(),
  });

  // The logs follow the selection: selecting a node shows its lines (the
  // panel's "All" chip still shows everything).
  const setNodeFilter = useLogsStore((s) => s.setNodeFilter);
  useEffect(() => {
    setNodeFilter(selectedNodeId);
  }, [selectedNodeId, setNodeFilter]);

  // Keep the focused node in view. Re-run when the orientation changes: the
  // node has moved under the viewport.
  useEffect(() => {
    if (selectedNodeId && lens === "flow") {
      const timer = setTimeout(() => centerOnNode(selectedNodeId), 60);
      return () => clearTimeout(timer);
    }
  }, [selectedNodeId, lens, orientation, centerOnNode]);

  if (!currentProject) {
    if (projectsLoading) {
      return (
        <div className="pipeline-error-page">
          <div className="error-content">
            <IconCircleDotted size={40} stroke={1.5} color="var(--primary)"
              className="animate-spin u-mb-4" />
            <h1>Loading project…</h1>
          </div>
        </div>
      );
    }
    return (
      <div className="pipeline-error-page">
        <div className="error-content">
          <IconFolderOff size={48} stroke={1} color={colors.textDim} className="u-mb-4" />
          <h1>Project not found</h1>
          <p>The project "{projectId}" does not exist.</p>
          <Button variant="primary" onClick={() => navigate("/projects")}>Back to Projects</Button>
        </div>
      </div>
    );
  }

  if (!currentPipeline) {
    // The configuration does not load: say why, and lead to each line to fix.
    if (pipelinesError && pipelinesData === undefined) {
      return (
        <>
          <ProjectConfigErrors projectId={projectId ?? ""} problems={problems} isChecking={isChecking} onFix={fixProblem} action={fixWithAI} />
          {aiFixDialog}
        </>
      );
    }
    // Only call it "not found" once the server listing has arrived and does
    // not contain it; while it is still loading, show a loading state.
    if (pipelinesData === undefined) {
      return (
        <div className="pipeline-error-page">
          <div className="error-content">
            <IconCircleDotted size={40} stroke={1.5} color="var(--primary)"
              className="animate-spin u-mb-4" />
            <h1>Loading pipeline…</h1>
            <p>Fetching “{pipelineId}”.</p>
          </div>
        </div>
      );
    }
    return (
      <div className="pipeline-error-page">
        <div className="error-content">
          <IconSitemap size={48} stroke={1} color={colors.textDim} className="u-mb-4" />
          <h1>Pipeline not found</h1>
          <p>The pipeline "{pipelineId}" does not exist in this project.</p>
          <Button variant="primary" onClick={() => navigate(routes.project(projectId ?? ""))}>Back to Project</Button>
        </div>
      </div>
    );
  }

  const onCanvas = lens === "flow";
  // The inspector follows the selection, on the canvas and in the list alike;
  // ⌘I hides it without losing the selection.
  const showCode = codeOpen && Boolean(projectId) && Boolean(selectedNodeId);
  // With the node's code open the code pane is its inspector (run, sample,
  // show in graph): a fourth column left the canvas a sliver.
  const inspectorOpen = !zenMode && Boolean(selection) && lens !== "yaml" && !inspectorHidden && !showCode;
  const selectedItem = selectedNodeId ? itemById.get(selectedNodeId) : undefined;

  /** From the explorer: here when it is drawn here, on its own pipeline otherwise. */
  const exploreNode = (id: string, pipeline: string) => {
    if (itemById.has(id)) {
      selectNodeById(id);
      if (onCanvas) centerOnNode(id);
    } else {
      openPipeline(pipeline, { kind: "node", id });
    }
  };

  /** An edit of the selected node, offered only when it is drawn from this pipeline. */
  const ownNode = !selectedItem?.pipeline || selectedItem.pipeline === pipelineId;
  const onlyHere = <T,>(edit: T): T | undefined => (ownNode ? edit : undefined);

  const nodeInspector = selectedNodeId && (
    <NodeFocus
      nodeId={selectedNodeId}
      pipelineId={selectedItem?.pipeline ?? pipelineId ?? ""}
      projectId={projectId}
      schema={schemaById.get(selectedNodeId) ?? null}
      isLoading={schemasLoading && (selectedItem?.pipeline ?? pipelineId) === pipelineId}
      fallback={selectedItem}
      execState={executionStates[selectedNodeId]}
      runningNodeId={runningNodeId}
      upstream={neighbours.upstream}
      downstream={neighbours.downstream}
      onSelectNode={selectNodeById}
      onSelectDataset={selectDatasetByName}
      onClose={clearSelection}
      onRunNode={runNode}
      onEditCode={() => openCode(selectedNodeId)}
      staleReasons={staleness?.find((f) => f.node === selectedNodeId)?.reasons}
      activeEnv={activeEnv}
      onRunSample={() => { runSample(selectedNodeId); setBottomPanelTab("preview"); }}
      onSetKey={onlyHere((key, value) => {
        void editing.apply(value == null ? `Reset ${key} on ${selectedNodeId}` : `Set ${key} = ${String(value)} on ${selectedNodeId}`,
          [{ op: "set", node: selectedNodeId, key, value }]);
      })}
      onExtractSubpipeline={onlyHere(() => openSubpipeline(selectedNodeId))}
      onExtractTemplate={onlyHere(() => openTemplate(selectedNodeId))}
      onRemoveNode={onlyHere(() => {
        void editing.removeNode(selectedNodeId).then((ok) => ok && clearSelection());
      })}
      onDisconnect={onlyHere((dataset) => {
        void editing.disconnect(selectedNodeId, dataset);
      })}
      onAddInput={onlyHere((dataset, alias) => {
        void editing.addInput(selectedNodeId, dataset, alias);
      })}
      onAddOutput={onlyHere((dataset, meta) => {
        void editing.addOutput(selectedNodeId, dataset, meta);
      })}
      onRemoveOutput={onlyHere((dataset) => {
        void editing.removeOutput(selectedNodeId, dataset);
      })}
      availableDatasets={datasetNames}
      onViewQualityReports={({ dataset, pipelineName }) =>
        navigate(
          `${routes.section(projectId ?? "", "quality")}?env=${encodeURIComponent(activeEnv ?? "")}` +
            `&pipeline_name=${encodeURIComponent(pipelineName)}` +
            `&dataset=${encodeURIComponent(dataset)}`
        )
      }
      onViewLogs={() => setLogsOpen(true)}
      onOpenYaml={() => setLens("yaml")}
      mlPlan={
        mlPlan?.pipeline === focusedPipeline
          ? mlPlan.nodes[schemaById.get(selectedNodeId)?.name ?? selectedItem?.name ?? selectedNodeId]
          : undefined
      }
      splitEnforcement={mlPlan?.split_enforcement}
      streamStatus={streamNodeStatus}
      streamTrend={selectedNodeId ? streamHistory.nodes[selectedNodeId]?.slice(-24) : undefined}
      onRestartStreamNode={
        activeExecutionId && streamPipelineStatus && streamNodeStatus
          ? () => {
              restartStreamingNode.mutate({
                executionId: activeExecutionId,
                streamExecutionId: streamPipelineStatus.stream_execution_id,
                node: selectedNodeId,
              });
            }
          : undefined
      }
      isRestartingStream={restartStreamingNode.isPending}
      streamPlanNode={streamPlanNode}
      isStreamNode={isPlainStream || selectedItem?.kind === "stream" || Boolean(streamNodeStatus)}
      startStreamLabel={isPlainStream ? "Start stream" : "Run pipeline"}
      onStartStream={guard(startStream)}
      startBlocked={runBlocked}
    />
  );

  const datasetInspector = selectedDatasetName && (
    <DatasetFocus
      name={selectedDatasetName}
      dataset={datasetByName.get(selectedDatasetName) ?? null}
      isLoading={datasetsLoading}
      isOnCanvas={isOnCanvas}
      onSelectNode={selectNodeById}
      onOpenPipeline={(name) => openPipeline(name, { kind: "dataset", id: selectedDatasetName })}
      onClose={clearSelection}
      projectId={projectId}
      preview={datasetPreview}
      resolvedPath={resolvedPaths.get(selectedDatasetName) ?? null}
    />
  );

  const addNodeForm = addNodeOpen && (
    <AddNodeForm
      onAdd={handleAddNode}
      onCancel={() => { setAddNodeOpen(false); setAddNodeInitial(undefined); setAddNodeError(null); }}
      error={addNodeError}
      existingNames={existingNodeNames}
      initial={addNodeInitial}
      functions={unboundFunctions}
      datasets={datasetNames}
      templates={allTemplates}
      writtenElsewhere={writtenElsewhere}
    />
  );

  // One set of canvas-tool props, drawn in two places: the editing tools in the
  // top bar, the zoom cluster on the canvas.
  const hudProps = {
    showLens: false,
    density: {
      setting: graphDensity,
      autoPick: resolveDensity("auto", dagItems.length, CANVAS_COMPACT_AT),
      onChange: setGraphDensity,
    },
    lens,
    onLensChange: setLens,
    orientation,
    onOrientationChange: setOrientation,
    scope,
    onScopeChange: hasChain ? setScope : undefined,
    groups: {
      count: canvasGroups.size,
      collapsed: collapsedGroups.size,
      onCollapseAll: () => setCollapsedGroups(new Set(canvasGroups.keys())),
      onExpandAll: () => setCollapsedGroups(new Set()),
    },
    onAddNode: () => setAddNodeOpen(true),
    addNodeTarget: pipelineId,
    search: (
      <CanvasFilterBar ref={filterInputRef} value={canvasFilter} onChange={setCanvasFilter}
        matches={highlight ? highlight.size : null}
        layers={presentLayers} />
    ),
    onZoomIn: onCanvas ? zoomIn : undefined,
    onZoomOut: onCanvas ? zoomOut : undefined,
    onFitView: onCanvas ? fitCanvas : undefined,
    onResetZoom: onCanvas ? resetZoom : undefined,
    showMinimap,
    onToggleMinimap: onCanvas ? () => setShowMinimap((v) => !v) : undefined,
    history: editing,
  };

  return (
    <div className="pipeline-page">
      {/* The header trail shows the name; the heading is for screen readers and the outline. */}
      <h1 className="sr-only">Pipeline {pipelineId}</h1>
      <PipelineTopBar
        lensTabs={<LensTabs lens={lens} onLensChange={setLens} />}
        tools={<HUDToolbar {...hudProps} parts="edit" />}
        projectId={projectId ?? ""}
        projectName={currentProject.name}
        pipelineId={pipelineId ?? ""}
        pipelineType={rawPipelineSpec?.type ?? "batch"}
        hasNodes={pipelineNodes.length > 0}
        isExecuting={isExecuting}
        onExecute={guard(startStream)}
        onValidate={runPreflight}
        onCancel={handleCancel}
        chain={chainStrip}
        chainStatus={chainStatus}
        runOptions={runOptions}
        runsFirst={upstream.map((u) => u.pipeline)}
        runBlocked={runBlocked}
        aiActions={aiActions}
        streamExecutionId={activeExecutionId}
        streamSummary={runStreamSummary}
        streamNodeCount={ownNodeNames.length}
        onOpenStream={() => {
          if (projectId && activeExecutionId) navigate(routes.stream(projectId, activeExecutionId));
        }}
      />
      {reviewOpen && projectId && pipelineId && (
        <PipelineReview
          projectId={projectId}
          pipeline={pipelineId}
          env={activeEnv || "dev"}
          onClose={() => setReviewOpen(false)}
          onOpenNode={(node) => {
            setReviewOpen(false);
            showInGraph(node);
          }}
          onExtend={(request) => {
            setReviewOpen(false);
            setExtendRequest(request);
          }}
        />
      )}
      {extendRequest !== null && projectId && pipelineId && (
        <AIDraftDialog
          projectId={projectId}
          mode={{
            kind: "extend",
            pipeline: pipelineId,
            request: extendRequest,
            // This pipeline's nodes (the graph may also draw its upstream chain).
            nodes: dagItems
              .filter((it) => !it.pipeline || it.pipeline === pipelineId)
              .filter((it) => it.type !== "dataset")
              .map((it) => ({ name: it.name ?? it.id, outputs: (it.outputs ?? []).map((o) => o.name) })),
          }}
          onClose={() => setExtendRequest(null)}
        />
      )}

      <div className="pipeline-workbench">
        {!zenMode && explorerOpen && projectId && (
          <>
            <div className="pipeline-explorer" style={{ flexBasis: explorerWidth }}>
              <PipelineExplorer
                functions={unboundFunctions}
                projectId={projectId}
                currentPipeline={pipelineId ?? ""}
                pipelines={pipelinesData?.pipelines ?? {}}
                selectedNodeId={selectedNodeId}
                selectedDataset={selectedDatasetName}
                onSelectNode={exploreNode}
                onSelectDataset={(name) => (onCanvas ? focusDatasetOnCanvas(name) : selectDatasetByName(name))}
              />
            </div>
            <ResizeHandle orientation="vertical" label="Resize explorer" value={explorerWidth}
              min={EXPLORER.min} max={EXPLORER.max} defaultValue={EXPLORER.initial} onChange={setExplorerWidth} />
          </>
        )}

        <div className="pipeline-center">
          <div className="pipeline-center-row">
            <div className="pipeline-canvas-area" data-lens={lens} ref={canvasAreaRef}>
              {pendingRun && (
                <RunNodeConfirm
                  nodeId={pendingRun.id}
                  nodeName={pendingRun.name ?? pendingRun.id}
                  env={activeEnv}
                  container={canvasAreaRef}
                  onRun={() => {
                    handleRunNode(pendingRun);
                    setPendingRun(null);
                  }}
                  onCancel={() => setPendingRun(null)}
                />
              )}
              <div className="pipeline-page__s1">
                {projectId && pipelineId && (
                  <ExecutionControls
                    pipelineName={pipelineId}
                    projectId={projectId}
                    onStatusChange={setExecStatus}
                    onActiveIdChange={setActiveExecutionId}
                  />
                )}
              </div>

              {/* Only the zoom floats on the canvas; the editing tools are in the top bar. */}
              <HUDToolbar {...hudProps} parts="viewport" />


              {pipelineNodes.length === 0 && lens !== "yaml" ? (
                <div className="pipeline-empty">
                  <EmptyState icon={IconCircleDotted} title="No nodes yet"
                    description={startable.length ? "Start from data you imported, or add a node of your own." : "Add your first node to build this pipeline."}
                    action={
                      <div className="pipeline-empty__starts">
                        {startable.map((d) => {
                          const p = proposalFor(d);
                          return (
                            <Button key={d} variant="secondary" size="sm" onClick={() => {
                              setAddNodeInitial({ reads: d, name: p.node, writes: p.output, run: p.run });
                              setAddNodeOpen(true);
                            }}>
                              Start from {d}
                            </Button>
                          );
                        })}
                        <Button variant="ghost" size="sm" onClick={() => setAddNodeOpen(true)}>+ Add first node</Button>
                      </div>
                    } />
                  {addNodeForm}
                </div>
              ) : lens === "yaml" ? (
                <PipelineSourceEditor
                  projectId={projectId ?? ""}
                  pipelineId={pipelineId ?? ""}
                  problems={problems}
                  onDraft={validateDraft}
                  revealLine={yamlReveal}
                />
              ) : (
                <div className="pipeline-flow" onDragOver={onCanvasDragOver} onDrop={onCanvasDrop}>
                  {lens === "list" ? (
                    <ContractList
                      rows={contractRows}
                      pipelineOrder={drawnPipelines}
                      currentPipeline={pipelineId ?? ""}
                      selectedId={selectedNodeId}
                      isLoading={schemasLoading}
                      runningNodeId={runningNodeId}
                      onSelect={selectNodeById}
                      onSelectDataset={focusDatasetOnCanvas}
                      onRunNode={runNode}
                      onOpenCode={openCode}
                      onShowOnCanvas={showOnCanvas}
                    />
                  ) : (
                    <DagCanvas
                      items={canvasItems}
                      datasets={datasetMap}
                      edgeClassName={(from: string, to: string) => lensEdgeClass(lineage, from, to)}
                      executionStates={shownStates}
                      streamStates={streamStates}
                      selection={selection}
                      lineage={lineage}
                      onSelect={(next) => {
                        // A collapsed group opens up when clicked.
                        if (next?.kind === "node" && next.id.startsWith(GROUP_PREFIX)) {
                          toggleGroup(next.id.slice(GROUP_PREFIX.length));
                          return;
                        }
                        setSelection(next);
                      }}
                      onOpenNode={openCode}
                      onConnectNodes={handleConnectNodes}
                      canConnect={editing.canConnect}
                      designStates={designStates}
                      freshness={freshness}
                      comments={commentCounts}
                      highlight={canvasHighlight}
                      onViewportReady={onViewportReady}
                      showMinimap={showMinimap || dagItems.length > MINIMAP_AUTO_NODES}
                      orientation={orientation}
                      strata={strata}
                      externals={externals}
                      reportZoom
                      fitMinZoom={PIPELINE_FIT_MIN_ZOOM}
                      traceOnHover
                      density={canvasDensity}
                      onOpenPipeline={(name) => openPipeline(name)}
                    />
                  )}

                  {debugRun?.execId && projectId && (
                    <DebugPanel projectId={projectId} executionId={debugRun.execId} onClose={clearDebugRun} />
                  )}

                  {breakpoint && (
                    <BreakpointBanner
                      breakpoint={breakpoint}
                      onInspect={() => selectNodeById(breakpoint.node)}
                      onDismiss={clearBreakpoint}
                    />
                  )}


                  {addNodeForm}

                  {pendingConnection && (
                    <ConnectionModal
                      open={Boolean(pendingConnection)}
                      onClose={() => setPendingConnection(null)}
                      sourceNode={pendingConnection.from}
                      targetNode={pendingConnection.to}
                      availableOutputs={pendingConnection.outputs}
                      targetInputs={pendingConnection.targetInputs}
                      onConnect={(dataset, alias) => {
                        void editing.addInput(pendingConnection.to, dataset, alias);
                      }}
                      onConnectAll={(datasets) => {
                        void editing.apply(
                          `Connect ${datasets.join(", ")} → ${pendingConnection.to}`,
                          datasets.map((dataset) => ({ op: "connect" as const, node: pendingConnection.to, dataset })),
                        );
                      }}
                    />
                  )}
                </div>
              )}

              <LogsStatusBar execStatus={execStatus} progress={progress} open={logsOpen}
                onToggle={() => setLogsOpen(!logsOpen)}
                lastRun={lastRun}
                diagnoseHref={(execStatus === "failed" || execStatus === "error") && activeExecutionId && projectId
                  ? routes.run(projectId, activeExecutionId) : undefined} />
            </div>

            {showCode && selectedNodeId && projectId && (
              <>
                <ResizeHandle orientation="vertical" panelAfter label="Resize code" value={codePaneWidth}
                  min={CODE.min} max={CODE.max} defaultValue={CODE.initial} onChange={setCodePaneWidth} />
                <div className="pipeline-code" style={{ flexBasis: codePaneWidth }}>
                  <NodeCodePane
                    projectId={projectId}
                    nodeId={selectedNodeId}
                    onClose={closeCode}
                    onSelectNode={(id) => openCode(id)}
                    onShowInGraph={showInGraph}
                    onRunNode={(id) => runNode(itemById.get(id) ?? { id })}
                    onRunSample={(id) => { runSample(id); setBottomPanelTab("preview"); }}
                  />
                </div>
              </>
            )}
          </div>

          {!zenMode && logsOpen && (
            <PipelineDock
              height={bottomPanelHeight}
              onHeightChange={setBottomPanelHeight}
              onClose={() => setLogsOpen(false)}
              tab={bottomPanelTab}
              onTabChange={setBottomPanelTab}
              counts={counts}
              sample={sample}
              projectId={projectId}
              itemById={itemById}
              activeEnv={activeEnv}
              problems={problems}
              pipelineId={pipelineId}
              isChecking={isChecking}
              onOpenProblem={openProblem}
              onFixProblem={fixProblem}
              fixWithAI={fixWithAI}
              activeExecutionId={activeExecutionId}
              isExecuting={isExecuting}
              pipelineNodes={pipelineNodes}
              executionStates={logStates}
              isStreamPipeline={isStreamPipeline}
              streamSummary={runStreamSummary}
              streamNodeNames={ownNodeNames}
              streamError={streamError}
              isPlainStream={isPlainStream}
              onStartStream={guard(startStream)}
              startBlocked={runBlocked}
              lastRun={lastRun}
              lastServedRun={lastServedRun}
            />
          )}
        </div>

        {inspectorOpen && (
          <>
            <ResizeHandle orientation="vertical" panelAfter label="Resize inspector" value={inspectorWidth}
              min={INSPECTOR.min} max={INSPECTOR.max} defaultValue={INSPECTOR.initial} onChange={setInspectorWidth} />
            <div className="pipeline-inspector" style={{ flexBasis: inspectorWidth }}>
              {nodeInspector || datasetInspector}

            </div>
          </>
        )}
      </div>

      {startCheck && (
        <StreamStartCheck
          plan={streamPlan && !streamPlan.ok ? streamPlan : startCheck}
          pipeline={pipelineId ?? ""}
          env={activeEnv || "base"}
          checking={streamPlanChecking}
          onCheckAgain={async () => {
            const { data: fresh } = await refetchStreamPlan();
            if (fresh?.ok) setStartCheck(null);
            else if (fresh) setStartCheck(fresh);
          }}
          onClose={() => setStartCheck(null)}
        />
      )}
      <PipelineDialogs
        extractDialog={extractDialog}
        subDialog={subDialog}
        runOptionsOpen={runOptionsOpen}
        pipelineId={pipelineId}
        activeEnv={activeEnv}
        pipelineNodes={pipelineNodes}
        pipelineType={rawPipelineSpec?.type}
        requiresDates={(rawPipelineSpec as { requires_dates?: boolean } | undefined)?.requires_dates !== false}
        hyperparams={mergedHyperparams(mlPlan?.nodes)}
        upstream={upstream.map((u) => u.pipeline)}
        selectedInThisPipeline={selectedInThisPipeline}
        onCloseRunOptions={() => setRunOptionsOpen(false)}
        onRunWithOptions={(o) => {
          setRunOptionsOpen(false);
          guard(() => runWithOptions(o))();
        }}
        confirmRun={confirmRun}
        confirmNode={confirmNode}
        onCancelConfirmRun={() => setConfirmRun(null)}
        onConfirmRun={() => {
          confirmRun?.();
          setConfirmRun(null);
        }}
        blocker={blocker}
        aiFixDialog={aiFixDialog}
      />
    </div>
  );
}
