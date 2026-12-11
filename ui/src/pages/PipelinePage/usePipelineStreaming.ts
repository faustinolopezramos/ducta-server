import { useCallback, useMemo, useState } from "react";
import { useExecutionStreaming } from "../../api/queries/executions";
import { useStreamPlan } from "../../api/queries/streamPlan";
import type { StreamPlan } from "../../api/queries/streamPlan";
import { useRestartStreamingNode } from "../../api/mutations";
import { useStreamHistory } from "../../hooks/useStreamHistory";
import { streamBadges, streamSummary } from "../../utils/streaming";
import type { usePipelineGraph } from "./usePipelineGraph";

type Graph = ReturnType<typeof usePipelineGraph>;

/**
 * A streaming (or hybrid) pipeline on the pipeline page: its queries while it runs,
 * its plan before it starts, and the selected node's stream status.
 */
export function usePipelineStreaming({
  projectId,
  pipelineId,
  activeEnv,
  activeExecutionId,
  isExecuting,
  rawPipelineSpec,
  pipelineNodes,
  selectedNodeId,
  schemaById,
  handleExecute,
}: {
  projectId: string | undefined;
  pipelineId: string | undefined;
  activeEnv: string;
  activeExecutionId: string | null | undefined;
  isExecuting: boolean;
  rawPipelineSpec: Graph["rawPipelineSpec"];
  pipelineNodes: Graph["pipelineNodes"];
  selectedNodeId: string | null | undefined;
  schemaById: Graph["schemaById"];
  handleExecute: () => void;
}) {
  // A streaming (or hybrid) run: the top bar says how many queries are up, and each
  // stream node on the canvas shows its own query. Same poll as the status panel's.
  const pipelineKind = (rawPipelineSpec?.type ?? "batch").toLowerCase();
  const { data: streamingData, dataUpdatedAt: streamingUpdatedAt } = useExecutionStreaming(
    activeExecutionId ?? "",
    isExecuting && (pipelineKind === "streaming" || pipelineKind === "hybrid"),
  );
  // Kept here, not in the Stream tab: closing the tab must not forget the last minutes.
  const streamHistory = useStreamHistory(streamingData, streamingUpdatedAt, activeExecutionId ?? "");
  // The queries this stream starts (the canvas may also draw an upstream chain): named while it starts.
  const ownNodeNames = useMemo(
    () =>
      (pipelineNodes as Array<{ id: string; name?: string; pipeline?: string }>)
        .filter((n) => !n.pipeline || n.pipeline === pipelineId)
        .map((n) => n.name ?? n.id),
    [pipelineNodes, pipelineId],
  );
  const streamStates = useMemo(() => streamBadges(streamingData), [streamingData]);
  const runStreamSummary = useMemo(() => streamSummary(streamingData), [streamingData]);
  const isStreamPipeline = pipelineKind === "streaming" || pipelineKind === "hybrid";
  // What the stream would do, per node, before it starts (`ducta stream plan`). Only for a pure
  // stream: a hybrid pipeline's batch phase may be what creates its streams' sources.
  const isPlainStream = pipelineKind === "streaming";
  const { data: streamPlan, refetch: refetchStreamPlan, isFetching: streamPlanChecking } = useStreamPlan(
    projectId ?? "",
    pipelineId ?? "",
    activeEnv || "base",
    isPlainStream,
  );
  // Start asks the plan first: a stream that cannot start says why instead of failing after it.
  const [startCheck, setStartCheck] = useState<StreamPlan | null>(null);
  const startStream = useCallback(async () => {
    if (isPlainStream) {
      const { data: fresh } = await refetchStreamPlan();
      if (fresh && !fresh.ok) {
        setStartCheck(fresh);
        return;
      }
    }
    handleExecute();
  }, [isPlainStream, refetchStreamPlan, handleExecute]);
  const restartStreamingNode = useRestartStreamingNode();
  const streamNodeStatus = useMemo(
    () =>
      selectedNodeId
        ? streamingData?.pipelines
            .flatMap((p) => p.nodes)
            .find((n) => n.node === selectedNodeId) ?? null
        : null,
    [selectedNodeId, streamingData],
  );
  const streamPlanNode = useMemo(
    () => (selectedNodeId && isPlainStream ? streamPlan?.nodes.find((n) => n.name === (schemaById.get(selectedNodeId)?.name ?? selectedNodeId)) ?? null : null),
    [selectedNodeId, isPlainStream, streamPlan, schemaById],
  );
  const streamPipelineStatus = useMemo(
    () =>
      selectedNodeId
        ? streamingData?.pipelines.find((p) => p.nodes.some((n) => n.node === selectedNodeId)) ?? null
        : null,
    [selectedNodeId, streamingData],
  );

  return {
    streamHistory,
    ownNodeNames,
    streamStates,
    runStreamSummary,
    isStreamPipeline,
    isPlainStream,
    streamPlan,
    refetchStreamPlan,
    streamPlanChecking,
    startCheck,
    setStartCheck,
    startStream,
    restartStreamingNode,
    streamNodeStatus,
    streamPlanNode,
    streamPipelineStatus,
  };
}
