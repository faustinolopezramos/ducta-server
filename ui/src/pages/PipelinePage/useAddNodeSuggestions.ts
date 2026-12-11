import { useCallback, useMemo } from "react";
import { useCodeIndex, useComments, useNodeTemplates, usePipelineTemplates, useProjectDatasets } from "../../api/queries";
import { moduleOf } from "./canvasEdits";

/** What Add node suggests: functions no node runs yet, the templates, and the catalog. */
export function useAddNodeSuggestions(projectId: string | undefined, pipelineId: string | undefined) {
  const { data: codeIndex } = useCodeIndex(projectId ?? "");
  const { data: projectDatasets } = useProjectDatasets(projectId ?? "");
  const { data: nodeTemplates } = useNodeTemplates(projectId ?? "");
  const { data: pipelineTemplates } = usePipelineTemplates(projectId ?? "");
  const allTemplates = useMemo(
    () => [
      ...(nodeTemplates?.templates ?? []),
      ...(pipelineTemplates?.templates ?? []).map((t) => ({ ...t, name: `pipeline:${t.name}` })),
    ],
    [nodeTemplates, pipelineTemplates],
  );
  const unboundFunctions = useMemo(() => {
    if (!codeIndex) return [];
    const bound = new Set(codeIndex.nodes.map((n) => `${n.module}:${n.function}`));
    return Object.entries(codeIndex.files)
      .flatMap(([file, fns]) => fns.map((f) => `${moduleOf(file)}:${f.name}`))
      .filter((run) => !bound.has(run) && !run.split(":")[1].startsWith("_"));
  }, [codeIndex]);
  const writtenElsewhere = useCallback(
    (dataset: string) => {
      const p = projectDatasets?.datasets.find((d) => d.name === dataset)?.producers[0]?.pipeline;
      return p && p !== pipelineId ? p : undefined;
    },
    [projectDatasets, pipelineId],
  );
  const datasetNames = useMemo(() => (projectDatasets?.datasets ?? []).map((d) => d.name).sort(), [projectDatasets]);

  return { codeIndex, projectDatasets, allTemplates, unboundFunctions, writtenElsewhere, datasetNames };
}

/** Open comment threads per node, drawn as a count on the canvas. */
export function useCommentCounts(projectId: string | undefined) {
  const { data: commentData } = useComments(projectId ?? "", {}, !!projectId);
  const commentCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const t of commentData?.threads ?? []) {
      if (!t.resolved && t.anchor.node) counts.set(t.anchor.node, (counts.get(t.anchor.node) ?? 0) + 1);
    }
    return counts;
  }, [commentData]);

  return commentCounts;
}
