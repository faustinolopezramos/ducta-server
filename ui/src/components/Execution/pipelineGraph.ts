import { parse } from "yaml";
import type { DagCanvasItem } from "../Pipeline/types";
import { nodeIoNames, streamEndpointFormats } from "../../utils/pipelineAdapter";

const asNames = (v: unknown): string[] =>
  Array.isArray(v) ? v.map(String) : v && typeof v === "object" ? Object.values(v as Record<string, unknown>).map(String) : typeof v === "string" ? [v] : [];

/**
 * A `kind: stream` node as the API returns it: the file keeps its endpoints and lookups
 * under `stream`, and the run's graph drew the node with no wire at all.
 */
function streamSpec(stream: any): Record<string, any> {
  const end = (v: unknown) => (v == null ? [] : Array.isArray(v) ? v : [v]);
  return {
    inputs: end(stream?.input),
    outputs: end(stream?.output),
    function: {
      params: Object.fromEntries(Object.entries(stream?.lookups ?? {}).map(([param, dataset]) => [param, { dataset }])),
    },
  };
}

/**
 * A format-2 pipeline file as canvas items — the graph as that version of the
 * file drew it: each node with what it reads and writes, depending on the
 * nodes that write what it reads. Null when the text is not a pipeline.
 */
export function itemsFromPipelineYaml(text: string, pipeline: string, aliases: Record<string, string> = {}): DagCanvasItem[] | null {
  let doc: any;
  try {
    doc = parse(text);
  } catch {
    return null;
  }
  const nodes = doc?.nodes;
  if (!nodes || typeof nodes !== "object" || Array.isArray(nodes)) return null;
  const io = (spec: any, side: "input" | "output") =>
    spec?.stream ? nodeIoNames(streamSpec(spec.stream), side, aliases) : asNames(spec?.[`${side}s`]);
  const formats = (spec: any, side: "input" | "output") =>
    spec?.stream ? streamEndpointFormats(streamSpec(spec.stream), side, aliases) : new Map<string, string>();
  const writer = new Map<string, string>();
  for (const [name, spec] of Object.entries<any>(nodes)) for (const out of io(spec, "output")) writer.set(out, name);
  return Object.entries<any>(nodes).map(([name, spec]) => {
    const inputs = io(spec, "input");
    const outputs = io(spec, "output");
    const inFormats = formats(spec, "input");
    const outFormats = formats(spec, "output");
    const deps = new Set([...inputs.map((d) => writer.get(d)).filter((w): w is string => !!w && w !== name), ...asNames(spec?.depends_on), ...asNames(spec?.after)]);
    return {
      id: name,
      name,
      type: spec?.kind ?? "transform",
      kind: spec?.stream || spec?.kind === "stream" ? ("stream" as const) : spec?.ml_stage ? ("ml" as const) : ("batch" as const),
      description: spec?.description,
      inputs: inputs.map((d) => ({ id: `${name}:in:${d}`, name: d, ...(inFormats.has(d) ? { format: inFormats.get(d) } : {}) })),
      outputs: outputs.map((d) => ({ id: `${name}:out:${d}`, name: d, ...(outFormats.has(d) ? { format: outFormats.get(d) } : {}) })),
      dependsOn: [...deps],
      pipeline,
    };
  });
}
