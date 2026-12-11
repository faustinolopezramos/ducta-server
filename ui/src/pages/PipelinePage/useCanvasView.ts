import { useCallback, useMemo, useRef, useState } from "react";
import { collapseGroups, groupsOf, worstState } from "../../components/Pipeline/canvasGroups";
import { EMPTY_FILTER, matchNodes, type CanvasFilterState } from "../../components/Pipeline/canvasFilter";
import type { nodesWithProblems } from "../../store/problemsStore";
import { medallionLayer } from "../../utils/nodePresentation";
import type { usePipelineGraph } from "./usePipelineGraph";

type Graph = ReturnType<typeof usePipelineGraph>;

/** Groups: a namespace collapsed into one box, and the run states drawn on it. */
export function useCanvasGroups({ dagItems, nodeStates }: { dagItems: Graph["dagItems"]; nodeStates: Graph["nodeStates"] }) {
  const [collapsedGroups, setCollapsedGroups] = useState<ReadonlySet<string>>(() => new Set());
  const canvasGroups = useMemo(() => groupsOf(dagItems), [dagItems]);
  const toggleGroup = useCallback((key: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);
  const canvasItems = useMemo(() => collapseGroups(dagItems, collapsedGroups), [dagItems, collapsedGroups]);

  const canvasStates = useMemo(() => {
    if (collapsedGroups.size === 0) return nodeStates;
    const out: Record<string, string> = { ...(nodeStates ?? {}) };
    for (const item of canvasItems) {
      if (item.type === "group") out[item.id] = worstState(item.members.map((m: string) => nodeStates?.[m])) ?? "";
    }
    return out;
  }, [canvasItems, collapsedGroups, nodeStates]);

  return { collapsedGroups, setCollapsedGroups, canvasGroups, toggleGroup, canvasItems, canvasStates };
}

/** Find on the canvas (`/`): the nodes the filter matches, lit on the canvas. */
export function useCanvasFilter({
  dagItems,
  canvasItems,
  collapsedGroups,
  designStates,
  freshness,
  nodeStates,
}: {
  dagItems: Graph["dagItems"];
  canvasItems: ReturnType<typeof collapseGroups>;
  collapsedGroups: ReadonlySet<string>;
  designStates: ReturnType<typeof nodesWithProblems>;
  freshness: Record<string, "fresh" | "stale" | "never">;
  nodeStates: Graph["nodeStates"];
}) {
  const [canvasFilter, setCanvasFilter] = useState<CanvasFilterState>(EMPTY_FILTER);
  const filterInputRef = useRef<HTMLInputElement>(null);
  const highlight = useMemo(
    () =>
      matchNodes(dagItems, canvasFilter, {
        problems: designStates,
        freshness,
        runState: nodeStates,
        layerOf: (item) => medallionLayer((item.outputs ?? []).map((o) => o.name)),
      }),
    [dagItems, canvasFilter, designStates, freshness, nodeStates],
  );
  // The filter matches nodes; a collapsed group is drawn as one box, which
  // stays lit when any of its members matches (it was dimmed whatever matched).
  const canvasHighlight = useMemo(() => {
    if (!highlight || collapsedGroups.size === 0) return highlight;
    const out = new Set(highlight);
    for (const item of canvasItems) {
      if (item.type === "group" && item.members.some((m: string) => highlight.has(m))) out.add(item.id);
    }
    return out;
  }, [highlight, collapsedGroups, canvasItems]);

  // Only the medallion layers this graph has get a filter chip.
  const presentLayers = useMemo(
    () => new Set(dagItems.map((item) => medallionLayer((item.outputs ?? []).map((o) => o.name))).filter(Boolean) as string[]),
    [dagItems],
  );

  return { canvasFilter, setCanvasFilter, filterInputRef, highlight, canvasHighlight, presentLayers };
}
