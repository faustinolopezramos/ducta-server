/** The four kinds of pipeline Ducta runs, in the order the app lists them. */
export const PIPELINE_TYPES = ["batch", "streaming", "hybrid", "ml"] as const;
export type PipelineType = (typeof PIPELINE_TYPES)[number];

const LABEL: Record<PipelineType, string> = { batch: "Batch", streaming: "Streaming", hybrid: "Hybrid", ml: "ML" };

/** What each kind does, in one line. */
export const PIPELINE_TYPE_HINT: Record<PipelineType, string> = {
  batch: "Runs to its end and stops",
  streaming: "Runs until you stop it",
  hybrid: "Runs its batch nodes to the end, then starts its streams",
  ml: "Trains, evaluates or scores with a model",
};

export function pipelineType(value: string | null | undefined): PipelineType {
  const t = (value ?? "").toLowerCase();
  return (PIPELINE_TYPES as readonly string[]).includes(t) ? (t as PipelineType) : "batch";
}

export function pipelineTypeLabel(value: string | null | undefined): string {
  return LABEL[pipelineType(value)];
}

/** Runs for as long as it is left to, so a duration, a p95 or a success rate says nothing about it. */
export const isStreamType = (value: string | null | undefined): boolean => pipelineType(value) === "streaming";

/** `2 batch · 1 ML`: what a project holds, by kind. */
export function typeCounts(types: Record<string, string> | undefined): string {
  const counts = new Map<PipelineType, number>();
  for (const t of Object.values(types ?? {})) {
    const k = pipelineType(t);
    counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  return PIPELINE_TYPES.filter((t) => counts.has(t))
    .map((t) => `${counts.get(t)} ${t === "ml" ? "ML" : t}`)
    .join(" · ");
}
