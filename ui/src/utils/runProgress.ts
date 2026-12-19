import type { StreamNodeBadge } from "./streaming";

const DONE = new Set(["success", "completed"]);
const FAILED = new Set(["failed", "error"]);

export interface RunProgress {
  /** This pipeline's nodes: how many finished, failed, or are live queries, of how many. */
  done: number;
  failed: number;
  live: number;
  total: number;
  /** The upstream pipeline the run is on, before it reaches this one's nodes. */
  upstream: { pipeline: string; step: number; steps: number } | null;
}

/**
 * How far a run is, counted over this pipeline's own nodes.
 *
 * A run also reports the nodes of the pipelines it runs first, which counted against
 * this one's total read "Completed · 4/1 nodes"; and a stream node reports through its
 * query, not through a node status, so a hybrid that worked read "4/5".
 */
export function runProgress({
  nodes,
  states,
  streams = {},
  upstream = [],
  finished = false,
}: {
  nodes: ReadonlyArray<{ id: string; kind?: string }>;
  states: Record<string, string>;
  streams?: Record<string, StreamNodeBadge>;
  upstream?: ReadonlyArray<{ pipeline: string; nodes: string[] }>;
  /** The run ended well: a stream node that did not fail did its part. */
  finished?: boolean;
}): RunProgress {
  const out: RunProgress = { done: 0, failed: 0, live: 0, total: nodes.length, upstream: null };
  let reached = false;
  for (const { id, kind } of nodes) {
    const state = states[id];
    const stream = streams[id];
    if (state || stream) reached = true;
    if (stream?.state === "failed" || (!stream && state && FAILED.has(state))) out.failed += 1;
    else if (state && DONE.has(state)) out.done += 1;
    else if (stream?.state === "active" || stream?.state === "restarting") out.live += 1;
    else if (finished && (kind === "stream" || stream)) out.done += 1;
  }
  if (!reached) {
    // The furthest upstream pipeline with a node that reported is the one running.
    for (let i = upstream.length - 1; i >= 0; i -= 1) {
      if (upstream[i].nodes.some((n) => states[n])) {
        out.upstream = { pipeline: upstream[i].pipeline, step: i + 1, steps: upstream.length };
        break;
      }
    }
  }
  return out;
}
