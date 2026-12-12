import type { GraphDensitySetting } from "../store/uiStore";

export type GraphDensity = "detailed" | "compact";

/** From this many pipelines the project map draws compact cards. */
export const MAP_COMPACT_AT = 9;
/** From this many nodes (Input/Output tags not counted) a pipeline canvas draws compact. */
export const CANVAS_COMPACT_AT = 13;

/**
 * Detailed while the graph is small enough to show every input and output on
 * it; compact past `compactAt` elements, unless the viewer chose one.
 */
export function resolveDensity(setting: GraphDensitySetting, count: number, compactAt: number): GraphDensity {
  if (setting !== "auto") return setting;
  return count >= compactAt ? "compact" : "detailed";
}
