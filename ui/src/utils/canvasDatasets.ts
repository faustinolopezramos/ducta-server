import type { ProjectDataset } from "../api/queries/datasets";
import type { CanvasDataset, DagCanvasItem } from "../components/Pipeline/types";

/**
 * What a canvas' dataset chips say: the project's registry, plus the format a stream node
 * declares inline on its endpoint. Without the registry every dataset of a run's graph
 * read "format not declared", whatever the catalog said.
 */
export function canvasDatasets(
  registry: readonly ProjectDataset[],
  items: readonly DagCanvasItem[],
): Map<string, CanvasDataset> {
  const map = new Map<string, CanvasDataset>();
  for (const d of registry) {
    map.set(d.name, {
      name: d.name,
      declared: (d.declared_in?.length ?? 0) > 0,
      format: d.format ?? null,
      path: d.path ?? null,
      writeMode: d.write_mode ?? null,
      schema: d.schema ?? null,
      layer: d.layer ?? null,
    });
  }
  for (const item of items) {
    for (const port of [...(item.inputs ?? []), ...(item.outputs ?? [])]) {
      if (!port.format) continue;
      const known = map.get(port.name);
      if (known?.declared && known.format) continue;
      map.set(port.name, { ...(known ?? { name: port.name }), declared: true, format: port.format });
    }
  }
  return map;
}
