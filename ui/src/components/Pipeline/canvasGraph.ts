import type { Node } from "@xyflow/react";
import { resolveDepId } from "../../utils/dagValidation";
import type { DagLayout, LayoutInputEdge } from "../../utils/dagLayout";
import type { Strata } from "../../utils/strata";
import type { BandLabelData } from "./BandLabelNode";
import { EXTERNAL_IN, EXTERNAL_OUT, isExternalId, type ExternalEnd } from "./ExternalNode";
import { GROUP_PREFIX } from "./canvasGroups";
import type { DagCanvasItem } from "./types";

/** The canvas' geometry and graph, apart from React: edges, chip slots, chain bands. */
export function notFresh(state: "fresh" | "stale" | "never" | undefined): "stale" | "never" | undefined {
  return state === "stale" || state === "never" ? state : undefined;
}

/** Space between two cards of the same layer, across the flow. */
export const NODE_GAP_X = 40;
/**
 * Space between layers, along the flow, at the least. Left to right needs
 * more: a dataset chip sits in that gap, and a chip is wide where it is short.
 * It grows with the chips a node stacks below itself (`layerGapFor`).
 */
export const LAYER_GAP = { vertical: 112, horizontal: 280 } as const;
/**
 * Where a dataset's chip sits: just past its writer's out port, once per
 * dataset however many nodes read it — the edges fan out from the chip. One
 * chip per edge drew the same name twice for a dataset read twice, one copy
 * over the other. A writer of several datasets stacks their chips along the
 * flow (down the page) or across it (left to right).
 */
export const CHIP_FIRST = 34;
export const CHIP_STEP = 34;
export const CHIP_HALF = 15;
/** Left to right: the chip starts this far past the port, and is this wide at most. */
export const CHIP_LEAD = 12;
export const CHIP_MAX_W = 240;
/** Room past the last chip before the next band starts. */
export const CHIP_CLEAR = 10;

/** How far past its writer's port the chips reach, along the flow. */
export function chipZone(orientation: "vertical" | "horizontal", stack: number): number {
  if (orientation === "horizontal") return CHIP_LEAD + CHIP_MAX_W + CHIP_CLEAR;
  return CHIP_FIRST + Math.max(stack - 1, 0) * CHIP_STEP + CHIP_HALF + CHIP_CLEAR;
}

export function layerGapFor(orientation: "vertical" | "horizontal", stack: number): number {
  return Math.max(LAYER_GAP[orientation], chipZone(orientation, stack) + 46);
}

/** Room the chain bands' labels take in their left gutter, down the page. */
export function bandGutter(strata: Strata | null | undefined): number {
  if (!strata?.bands.length) return 0;
  const chars = Math.max(...strata.bands.map((b) => (b.layer ? b.layer.length + 1 : 0) + b.pipeline.length));
  return Math.min(300, Math.round(chars * 7 + 44));
}
export const NODE_WIDTH = 240; // = .node-card width in pipeline-canvas.css
/** The card is a single line now; React Flow's measurement replaces this. */
export const NODE_HEIGHT_ESTIMATE = 42;
export const CANVAS_PADDING = 56;
/** How far a band reaches past its first and last cards, into the gap between bands. */
export const BAND_INSET = 40;

/**
 * The edges of the graph, one per dataset that crosses them.
 *
 * In ducta an edge exists *because* a dataset connects two nodes: a node that
 * writes `silver.clean` and one that reads it are wired by that name. So the
 * edge set is built from that matching, and two nodes sharing two datasets get
 * two edges with two chips — the old canvas de-duplicated by `from→to` pair and
 * silently collapsed them into one unlabelled line.
 *
 * An explicit `dependencies` entry with no dataset behind it still produces an
 * edge, just without a chip: ordering the runtime enforces is real information
 * even when no data flows across it.
 */
export function edgeKeyFor(from: string, to: string, dataset: string | null): string {
  return `${from}->${to}->${dataset ?? "*"}`;
}

export type GraphEdge = LayoutInputEdge & {
  dataset: string | null;
  /** Several datasets drawn as one edge (between collapsed groups). */
  names?: string[];
};

export function buildEdges(items: DagCanvasItem[]): GraphEdge[] {
  const known = items.map((it) => ({ id: it.id, name: it.name ?? it.id }));
  const byId = new Map(items.map((it) => [it.id, it]));

  // dataset name → ids of the nodes that write it
  const producers = new Map<string, string[]>();
  for (const item of items) {
    for (const out of item.outputs ?? []) {
      if (!out?.name) continue;
      const list = producers.get(out.name);
      if (list) list.push(item.id);
      else producers.set(out.name, [item.id]);
    }
  }

  const edges: GraphEdge[] = [];
  const seen = new Set<string>();

  // Dataset-derived edges, with the port each end belongs to.
  for (const target of items) {
    const inputs = target.inputs ?? [];
    for (let toPort = 0; toPort < inputs.length; toPort++) {
      const name = inputs[toPort]?.name;
      if (!name) continue;
      for (const fromId of producers.get(name) ?? []) {
        if (fromId === target.id) continue;
        const key = edgeKeyFor(fromId, target.id, name);
        if (seen.has(key)) continue;
        seen.add(key);
        const source = byId.get(fromId);
        const fromPort = (source?.outputs ?? []).findIndex((o) => o.name === name);
        edges.push({
          from: fromId,
          to: target.id,
          dataset: name,
          key,
          ...(fromPort >= 0 ? { fromPort } : {}),
          toPort,
        });
      }
    }
  }

  // Explicit dependencies that no dataset already accounts for.
  for (const item of items) {
    for (const dep of item.dependsOn) {
      const fromId = resolveDepId(dep, known);
      if (!fromId || fromId === item.id) continue;
      const covered = edges.some((e) => e.from === fromId && e.to === item.id);
      if (covered) continue;
      const key = edgeKeyFor(fromId, item.id, null);
      if (seen.has(key)) continue;
      seen.add(key);
      edges.push({ from: fromId, to: item.id, dataset: null, key });
    }
  }

  return mergeGroupEdges(edges);
}

/**
 * A collapsed group reads and writes every dataset of its members, so two
 * groups were joined by one curve per dataset, side by side, with one chip
 * between them. Between a group and anything else, one edge per pair now
 * stands for all its datasets, labelled with how many.
 */
export function mergeGroupEdges(edges: GraphEdge[]): GraphEdge[] {
  const isGroup = (id: string) => id.startsWith(GROUP_PREFIX);
  const byPair = new Map<string, GraphEdge[]>();
  for (const e of edges) {
    if (!e.dataset || !(isGroup(e.from) || isGroup(e.to))) continue;
    const pair = `${e.from}->${e.to}`;
    byPair.set(pair, [...(byPair.get(pair) ?? []), e]);
  }
  const merged = new Set<GraphEdge>();
  const out: GraphEdge[] = [];
  for (const e of edges) {
    const group = e.dataset ? byPair.get(`${e.from}->${e.to}`) : undefined;
    if (!group || group.length < 2) {
      out.push(e);
      continue;
    }
    if (merged.has(group[0])) continue;
    merged.add(group[0]);
    out.push({
      from: e.from,
      to: e.to,
      dataset: null,
      key: `${e.from}->${e.to}->datasets`,
      names: group.map((g) => g.dataset!),
    });
  }
  return out;
}

/** The boundary nodes, as canvas items wired by the datasets they stand for. */
export function externalItems(externals: ExternalEnd[] | undefined): DagCanvasItem[] {
  return (externals ?? []).map((end) =>
    end.side === "in"
      ? {
          id: EXTERNAL_IN + end.dataset,
          name: end.dataset,
          type: "external",
          dependsOn: [],
          inputs: [],
          outputs: [{ id: `${EXTERNAL_IN}${end.dataset}-out`, name: end.dataset }],
          end,
        }
      : {
          id: EXTERNAL_OUT + end.dataset,
          name: end.dataset,
          type: "external",
          dependsOn: [],
          inputs: [{ id: `${EXTERNAL_OUT}${end.dataset}-in`, name: end.dataset }],
          outputs: [],
          end,
        },
  );
}

/** Each dataset's chip: its writer and the edges it fans out to, keyed by the edge that carries it. */
export interface ChipSlot {
  carrier: string;
  members: string[];
  /** Its place among its writer's chips, and how many there are. */
  index: number;
  count: number;
}

export function chipSlots(edges: GraphEdge[]): Map<string, ChipSlot> {
  const byWriter = new Map<string, Map<string, { port: number; edges: string[] }>>();
  for (const e of edges) {
    if (!e.dataset || isExternalId(e.from) || isExternalId(e.to)) continue;
    const writer = byWriter.get(e.from) ?? new Map();
    byWriter.set(e.from, writer);
    const slot = writer.get(e.dataset) ?? { port: e.fromPort ?? 0, edges: [] };
    slot.edges.push(e.key!);
    writer.set(e.dataset, slot);
  }
  const out = new Map<string, ChipSlot>();
  for (const writer of byWriter.values()) {
    const ordered = [...writer.values()].sort((a, b) => a.port - b.port);
    ordered.forEach((slot, index) => {
      out.set(slot.edges[0], { carrier: slot.edges[0], members: slot.edges, index, count: ordered.length });
    });
  }
  return out;
}
export interface BandSpan {
  band: number;
  /** Along the flow: where the band's ground starts and ends. */
  from: number;
  to: number;
}

/**
 * Where each band's ground runs. A band used to reach a fixed 40 px past its
 * last cards, so the line between two bands fell on the chips just below the
 * upper band's cards. The line now falls past those chips (`zone`), in the
 * gap before the next band's cards.
 */
export function bandSpansOf(layout: DagLayout, zone: number): BandSpan[] {
  const bands = layout.bands;
  const lines = bands.slice(0, -1).map((b, i) => Math.min(b.end + zone, bands[i + 1].start - 12));
  return bands.map((b, i) => ({
    band: b.band,
    from: i === 0 ? b.start - BAND_INSET : lines[i - 1],
    to: i === bands.length - 1 ? b.end + BAND_INSET : lines[i],
  }));
}

/**
 * One label per chain band. Down the page it sits in the gutter left of the
 * cards, at the band's top, so no edge entering the band runs under it; left
 * to right it sits above the band. As nodes they render above the edges; they
 * are not selectable, draggable or measured into the layout.
 */
export function bandLabelNodes(
  spans: BandSpan[],
  strata: Strata | null | undefined,
  orientation: "vertical" | "horizontal",
): Node[] {
  if (!strata || spans.length === 0) return [];
  return spans.flatMap((span) => {
    const band = strata.bands[span.band];
    if (!band) return [];
    const data: BandLabelData = {
      layer: band.layer ?? null,
      pipeline: band.pipeline,
      current: Boolean(band.current),
      sticky: orientation === "vertical",
    };
    return [
      {
        id: `band-label:${band.pipeline}`,
        type: "bandLabel",
        position: orientation === "vertical" ? { x: 12, y: span.from + 8 } : { x: span.from + 10, y: 10 },
        data: data as unknown as Record<string, unknown>,
        draggable: false,
        selectable: false,
        connectable: false,
        focusable: false,
        style: { pointerEvents: "none" },
      },
    ];
  });
}
