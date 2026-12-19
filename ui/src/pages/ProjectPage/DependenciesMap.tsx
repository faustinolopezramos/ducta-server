import { useNavigate } from "react-router-dom";
import { useCallback, useMemo, useRef, useState } from "react";
import {
  useProjectDatasets,
  useProjectDependencies,
  useServerProjectPipelines,
} from "../../api/queries";
import { computeLineage, lensEdgeClass } from "../../utils/lineage";
import { EmptyState } from "../../components/ui/EmptyState";
import { Skeleton } from "../../components/ui/Skeleton";
import { DagCanvas } from "../../components/Pipeline/DagCanvas";
import { lensTitle } from "../../utils/lineage";
import { formatGlyph } from "../../utils/nodePresentation";
import { pipelineTypeLabel } from "../../utils/pipelineType";
import { dependsOnFromEdges } from "../../utils/pipelineChain";
import { useUIStore } from "../../store/uiStore";
import { IconSitemap, IconArrowRight, IconArrowDown, IconZoomIn, IconZoomOut, IconListDetails } from "@tabler/icons-react";
import { MAP_COMPACT_AT, resolveDensity, type GraphDensity } from "../../utils/graphDensity";
import { ZoomReadout } from "../../components/Pipeline/HUDToolbar";
import type { CanvasViewport } from "../../components/Pipeline/useCanvasViewport";
import { routes } from "../../utils/routes";

/** Boundary datasets listed per side before the rest are summarised: in the focus panel, on a detailed card. */
const MAX_BOUNDARY = 8;
const MAX_ON_CARD = 3;

const LAYER_RANK = { bronze: 1, silver: 2, gold: 3 } as const;

/**
 * The medallion layer a pipeline lands its data in: the highest layer among
 * what it publishes (what it reads when it publishes nothing tagged).
 */
function pipelineLayer(edges: { consumes: DatasetRef[]; publishes: DatasetRef[] } | undefined) {
  const pick = (refs: DatasetRef[]) =>
    refs.reduce<DatasetRef["layer"]>(
      (best, r) => (r.layer && (!best || LAYER_RANK[r.layer] > LAYER_RANK[best]) ? r.layer : best),
      null,
    );
  return edges ? (pick(edges.publishes) ?? pick(edges.consumes)) : null;
}

interface DatasetRef {
  name: string;
  format: string | null;
  layer: "bronze" | "silver" | "gold" | null;
}

/** One side of a pipeline's data boundary, as read off its supernode card. */
function BoundaryList({ label, refs, max = MAX_BOUNDARY }: { label: string; refs: DatasetRef[]; max?: number }) {
  if (refs.length === 0) return null;
  const shown = refs.slice(0, max);
  const rest = refs.length - shown.length;
  return (
    <div className="supernode-boundary-side">
      <span className="supernode-boundary-label">{label}</span>
      {shown.map((ref) => (
        <span key={ref.name} className="supernode-dataset" data-layer={ref.layer ?? undefined}>
          <span className="supernode-swatch" aria-hidden="true" />
          <span className="supernode-dataset-glyph" aria-hidden="true">
            {formatGlyph(ref.format)}
          </span>
          <span className="supernode-dataset-name">{ref.name}</span>
        </span>
      ))}
      {rest > 0 && <span className="supernode-more">+{rest} more</span>}
    </div>
  );
}

/**
 * Project map: the pipelines of a project as supernodes, edges labelled with
 * the datasets they share.
 *
 * The pipelines are the subject of this screen, so they get the whole window
 * and the whole click: a card opens its pipeline, no small target inside it to
 * hit. The dependency lens — which pipelines feed this one, which consume it —
 * follows hover and focus instead of costing a click, which leaves the single
 * click free for the one thing you actually come here to do.
 */
export function ProjectDependenciesView({ projectId }: { projectId: string }) {
  const navigate = useNavigate();
  const viewport = useRef<CanvasViewport | null>(null);
  const onViewportReady = useCallback((v: CanvasViewport) => {
    viewport.current = v;
  }, []);
  const { data, isLoading, isError } = useProjectDependencies(projectId);
  const { data: pipelinesData } = useServerProjectPipelines(projectId);
  const { data: datasetsData } = useProjectDatasets(projectId);
  /** Pipeline under the cursor or keyboard focus — drives the lens, not selection. */
  const [focused, setFocused] = useState<string | null>(null);
  /** The map's own direction (left-to-right unless the viewer turned it). */
  const orientation = useUIStore((s) => s.mapOrientation);
  const setOrientation = useUIStore((s) => s.setMapOrientation);
  const densitySetting = useUIStore((s) => s.mapDensity);
  const setDensity = useUIStore((s) => s.setMapDensity);

  const { items, labels, parents } = useMemo(() => {
    const pipelines = Object.keys(data?.pipelines ?? {});
    const dependsOn = dependsOnFromEdges(pipelines, data?.edges ?? []);
    // A pipeline may wait for another with no dataset between them (`depends_on`).
    for (const [p, deps] of Object.entries(data?.pipeline_depends_on ?? {})) {
      for (const d of deps) if (d !== p) dependsOn.get(p)?.add(d);
    }
    const edgeDatasets = new Map<string, Set<string>>();
    for (const edge of data?.edges ?? []) {
      if (edge.from_pipeline === edge.to_pipeline) continue;
      const key = `${edge.from_pipeline}->${edge.to_pipeline}`;
      if (!edgeDatasets.has(key)) edgeDatasets.set(key, new Set());
      if (edge.dataset) edgeDatasets.get(key)!.add(edge.dataset);
    }
    const labels = new Map<string, string>();
    for (const [key, datasets] of edgeDatasets) {
      const list = [...datasets];
      if (list.length > 0) {
        // Drawn only along the path in focus (see `edgeLabel` below), so the
        // full name fits; on every edge at once they were the map's noise.
        labels.set(key, list.length === 1 ? list[0] : `${list.length} datasets`);
      }
    }
    return {
      items: pipelines.map((p) => ({
        id: p,
        dependsOn: [...(dependsOn.get(p) ?? [])],
        nodeCount: (data?.pipelines?.[p] ?? []).length,
        nodes: data?.pipelines?.[p] ?? [],
      })),
      labels,
      parents: new Map(pipelines.map((p) => [p, [...(dependsOn.get(p) ?? [])]])),
    };
  }, [data]);

  /**
   * Each pipeline's interface with the rest of the project: the datasets it
   * consumes from outside itself, and the ones it publishes for others.
   *
   * This is what a pipeline *is* at project altitude. The card used to list up
   * to six truncated node names instead, which says nothing about how the
   * pipelines fit together.
   */
  const boundary = useMemo(() => {
    const result = new Map<string, { consumes: DatasetRef[]; publishes: DatasetRef[] }>();
    for (const d of datasetsData?.datasets ?? []) {
      const producerPipelines = new Set(
        d.producers.map((p) => p.pipeline).filter(Boolean) as string[]
      );
      const consumerPipelines = new Set(
        d.consumers.map((c) => c.pipeline).filter(Boolean) as string[]
      );
      const ref: DatasetRef = { name: d.name, format: d.format ?? null, layer: d.layer ?? null };

      for (const pipeline of consumerPipelines) {
        // Read from outside this pipeline: nobody inside it writes the dataset.
        if (producerPipelines.has(pipeline)) continue;
        const entry = result.get(pipeline) ?? { consumes: [], publishes: [] };
        entry.consumes.push(ref);
        result.set(pipeline, entry);
      }
      for (const pipeline of producerPipelines) {
        // Published: somebody outside this pipeline reads it, or nobody does
        // (a terminal output is still this pipeline's product).
        const readElsewhere = [...consumerPipelines].some((c) => c !== pipeline);
        if (consumerPipelines.size > 0 && !readElsewhere) continue;
        const entry = result.get(pipeline) ?? { consumes: [], publishes: [] };
        entry.publishes.push(ref);
        result.set(pipeline, entry);
      }
    }
    return result;
  }, [datasetsData]);

  const lineage = useMemo(() => computeLineage(focused, parents), [focused, parents]);
  /**
   * A small project shows each pipeline's inputs and outputs on its card; a
   * large one (MAP_COMPACT_AT pipelines and up) counts them, so the cards stay
   * one size and line up, and lists them in the focus panel.
   */
  const density = resolveDensity(densitySetting, items.length, MAP_COMPACT_AT);
  const detailed = density === "detailed";

  /**
   * An edge says which datasets it carries only where it touches the pipeline
   * in focus: what it reads, what it hands on. The rest of the lit path stays
   * a line, or a large lineage would be a wall of names.
   */
  const edgeLabel = useCallback(
    (from: string, to: string) =>
      focused && (from === focused || to === focused) ? (labels.get(`${from}->${to}`) ?? null) : null,
    [focused, labels],
  );
  /** The focus panel takes the side of the map away from the card in focus. */
  const [panelSide, setPanelSide] = useState<"left" | "right">("right");
  const mapRef = useRef<HTMLDivElement | null>(null);
  const focusCard = useCallback((id: string, card: HTMLElement) => {
    const map = mapRef.current?.getBoundingClientRect();
    const box = card.getBoundingClientRect();
    if (map) setPanelSide(box.left + box.width / 2 > map.left + map.width / 2 ? "left" : "right");
    setFocused(id);
  }, []);

  const open = (pipelineId: string) => navigate(routes.pipeline(projectId, pipelineId));

  if (isLoading) {
    return (
      <div className="project-map project-map--placeholder">
        <Skeleton variant="block" height="100%" />
      </div>
    );
  }
  if (isError) {
    return (
      <div className="project-map project-map--placeholder">
        <EmptyState
          icon={IconSitemap}
          title="Could not load the project map"
          description="Check that the API is reachable and try again."
        />
      </div>
    );
  }
  if (items.length === 0) {
    return (
      <div className="project-map project-map--placeholder">
        <EmptyState icon={IconSitemap} title="No pipelines in this project yet" />
      </div>
    );
  }

  const hasCrossEdges = labels.size > 0 || items.some((i) => i.dependsOn.length > 0);

  return (
    <div className="project-map" ref={mapRef}>
      <MapViewportControls
        viewport={viewport}
        orientation={orientation}
        onOrientation={setOrientation}
        density={density}
        auto={densitySetting === "auto"}
        onDensity={setDensity}
      />
      <ul className="project-map-legend" aria-label="Dataset layers">
        <li data-layer="bronze"><span className="supernode-swatch" aria-hidden="true" />Bronze</li>
        <li data-layer="silver"><span className="supernode-swatch" aria-hidden="true" />Silver</li>
        <li data-layer="gold"><span className="supernode-swatch" aria-hidden="true" />Gold</li>
      </ul>
      <DagCanvas
        items={items}
        // An overview: it opens whole as long as its names can be read; a larger
        // project opens from the top, and Fit still shows it all.
        fitMinZoom={detailed ? 0.55 : 0.5}
        // No dataset chips sit between the columns here, only a label on the
        // path in focus, so the layers pack closer than on a pipeline canvas.
        layerGap={orientation === "horizontal" ? (detailed ? 220 : 176) : detailed ? 112 : 96}
        onViewportReady={onViewportReady}
        reportZoom
        orientation={orientation}
        edgeLabel={edgeLabel}
        edgeClassName={(from, to) => lensEdgeClass(lineage, from, to)}
        renderItem={(item) => {
          const pipelineType = pipelinesData?.pipelines?.[item.id]?.type ?? "batch";
          const lensDir = lineage
            ? lineage.upstream.has(item.id) ? "up"
            : lineage.downstream.has(item.id) ? "down"
            : null
            : null;
          const lensDepth =
            lensDir === "up"
              ? lineage!.upstream.get(item.id)
              : lineage?.downstream.get(item.id);
          const isFocused = focused === item.id;
          const dimmed = lineage ? !isFocused && !lensDir : false;
          const edges = boundary.get(item.id);
          const layer = pipelineLayer(edges);
          const ins = edges?.consumes.length ?? 0;
          const outs = edges?.publishes.length ?? 0;
          return (
            <div
              role="button"
              tabIndex={0}
              aria-label={`Open pipeline ${item.id}, ${item.nodeCount} ${item.nodeCount === 1 ? "node" : "nodes"}`}
              className={`pipeline-supernode ${detailed ? "pipeline-supernode--detailed" : ""} ${isFocused ? "focused" : ""} ${dimmed ? "dag-dimmed" : ""} ${lensDir ? `lens-${lensDir}` : ""}`}
              data-layer={layer ?? undefined}
              onClick={() => open(item.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  open(item.id);
                }
              }}
              onMouseEnter={(e) => focusCard(item.id, e.currentTarget)}
              onMouseLeave={() => setFocused((cur) => (cur === item.id ? null : cur))}
              onFocus={(e) => focusCard(item.id, e.currentTarget)}
              onBlur={() => setFocused((cur) => (cur === item.id ? null : cur))}
            >
              {lensDir && lensDepth != null && (
                <span
                  className={`lens-tag lens-tag-${lensDir}`}
                  title={lensTitle(lensDir, lensDepth)}
                >
                  {lensDir === "up" ? "\u2191" : "\u2193"}{lensDepth}
                </span>
              )}
              <div className="supernode-head">
                <span className="supernode-name">{item.id}</span>
                <IconArrowRight className="supernode-go" size={16} stroke={2} />
              </div>
              <div className="supernode-meta">
                <span className="supernode-type" data-type={pipelineType}>{pipelineTypeLabel(pipelineType)}</span>
                <span className="supernode-count">
                  {item.nodeCount} node{item.nodeCount !== 1 ? "s" : ""}
                </span>
                {!detailed && (ins > 0 || outs > 0) && (
                  <span className="supernode-count supernode-io">
                    {ins} in · {outs} out
                  </span>
                )}
              </div>
              {detailed && edges && (ins > 0 || outs > 0) && (
                <div className="supernode-boundary">
                  <BoundaryList label="Reads" refs={edges.consumes} max={MAX_ON_CARD} />
                  <BoundaryList label="Publishes" refs={edges.publishes} max={MAX_ON_CARD} />
                </div>
              )}
            </div>
          );
        }}
      />
      {focused && !detailed && <FocusPanel side={panelSide} name={focused} type={pipelinesData?.pipelines?.[focused]?.type ?? "batch"} nodeCount={items.find((i) => i.id === focused)?.nodeCount ?? 0} edges={boundary.get(focused)} />}
      {/* With one pipeline there is nothing to connect, so the hint would only add noise. */}
      {!hasCrossEdges && items.length > 1 && (
        <p className="project-map-hint">
          No cross-pipeline dependencies detected. Pipelines neither declare dependencies on each
          other's nodes nor consume each other's output datasets.
        </p>
      )}
    </div>
  );
}

/**
 * The pipeline in focus, in full: every dataset it reads from other pipelines
 * and every one it publishes. The cards only count them, so that on a large
 * project they stay one size and line up; the names come here, on hover or
 * keyboard focus, beside the map rather than over it.
 */
function FocusPanel({
  side,
  name,
  type,
  nodeCount,
  edges,
}: {
  side: "left" | "right";
  name: string;
  type: string;
  nodeCount: number;
  edges: { consumes: DatasetRef[]; publishes: DatasetRef[] } | undefined;
}) {
  const empty = !edges || (edges.consumes.length === 0 && edges.publishes.length === 0);
  return (
    <aside className={`project-map-focus project-map-focus--${side}`} aria-label={`Pipeline ${name}`}>
      <div className="project-map-focus-head">
        <span className="project-map-focus-name">{name}</span>
        <span className="supernode-meta">
          <span className="supernode-type">{type}</span>
          <span className="supernode-count">
            {nodeCount} node{nodeCount !== 1 ? "s" : ""}
          </span>
        </span>
      </div>
      {empty ? (
        <p className="project-map-focus-empty">Reads and publishes no dataset shared with other pipelines.</p>
      ) : (
        <div className="supernode-boundary">
          <BoundaryList label="Reads" refs={edges.consumes} />
          <BoundaryList label="Publishes" refs={edges.publishes} />
        </div>
      )}
    </aside>
  );
}

/**
 * The map's viewport controls, as on the pipeline canvas: it opened on part of
 * a tall project with no way to zoom out or frame it but the wheel.
 */
function MapViewportControls({
  viewport,
  orientation,
  onOrientation,
  density,
  auto,
  onDensity,
}: {
  viewport: React.MutableRefObject<CanvasViewport | null>;
  orientation: "vertical" | "horizontal";
  onOrientation: (o: "vertical" | "horizontal") => void;
  density: GraphDensity;
  /** The density follows the project's size (nobody chose one). */
  auto: boolean;
  onDensity: (d: GraphDensity) => void;
}) {
  const detailed = density === "detailed";
  const densityLabel = detailed ? "Hide datasets on cards" : "Show datasets on cards";
  const next = orientation === "horizontal" ? "vertical" : "horizontal";
  return (
    <div className="canvas-controls canvas-controls--bottom-left project-map-controls" role="group" aria-label="Map viewport" data-no-pan>
      <button type="button" className="canvas-icon-btn" onClick={() => viewport.current?.zoomOut()} title="Zoom out" aria-label="Zoom out">
        <IconZoomOut size={16} stroke={1.75} />
      </button>
      <ZoomReadout onReset={() => viewport.current?.resetZoom()} />
      <button type="button" className="canvas-icon-btn" onClick={() => viewport.current?.zoomIn()} title="Zoom in" aria-label="Zoom in">
        <IconZoomIn size={16} stroke={1.75} />
      </button>
      <span className="canvas-controls-sep" aria-hidden="true" />
      <button type="button" className="canvas-text-btn" onClick={() => viewport.current?.fitCanvas({ whole: true })} title="Fit the map" aria-label="Fit map">
        Fit
      </button>
      <span className="canvas-controls-sep" aria-hidden="true" />
      <button
        type="button"
        className="canvas-icon-btn"
        onClick={() => onOrientation(next)}
        title={next === "vertical" ? "Lay out top to bottom" : "Lay out left to right"}
        aria-label={next === "vertical" ? "Lay out top to bottom" : "Lay out left to right"}
      >
        {next === "vertical" ? <IconArrowDown size={16} stroke={1.75} /> : <IconArrowRight size={16} stroke={1.75} />}
      </button>
      <button
        type="button"
        className="canvas-icon-btn"
        aria-pressed={detailed}
        onClick={() => onDensity(detailed ? "compact" : "detailed")}
        title={auto ? `${densityLabel} (now set by the project's size)` : densityLabel}
        aria-label={densityLabel}
      >
        <IconListDetails size={16} stroke={1.75} />
      </button>
    </div>
  );
}
