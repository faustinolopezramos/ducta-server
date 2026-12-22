/** Pieces of the pipeline canvas drawn inside React Flow: the band behind each stratum, and the bridge that reports the viewport. */
import { useEffect, type CSSProperties } from "react";
import { ViewportPortal } from "@xyflow/react";
import { type DagLayout } from "../../utils/dagLayout";
import type { Strata } from "../../utils/strata";
import { useCanvasViewport, type CanvasViewport } from "./useCanvasViewport";
import type { BandSpan } from "./canvasGraph";

/**
 * One band per pipeline of the chain, drawn in the canvas' own coordinates so
 * it pans and zooms with the cards. Across the flow a band spans the whole
 * drawing.
 */
export function StrataBands({
  spans,
  layout,
  strata,
  orientation,
}: {
  spans: BandSpan[];
  layout: DagLayout;
  strata: Strata | null;
  orientation: "vertical" | "horizontal";
}) {
  if (!strata || spans.length === 0) return null;
  const vertical = orientation === "vertical";

  return (
    <ViewportPortal>
      {spans.map((span) => {
        const band = strata.bands[span.band];
        if (!band) return null;
        const length = span.to - span.from;
        const style: CSSProperties = vertical
          ? { transform: `translate(0px, ${span.from}px)`, width: layout.width, height: length }
          : { transform: `translate(${span.from}px, 0px)`, width: length, height: layout.height };
        return (
          // The label is a node of its own (bandLabelNodes), drawn above the edges.
          <div
            key={band.pipeline}
            className={`strata-band${band.current ? " current" : ""}`}
            data-orientation={orientation}
            data-layer={band.layer ?? undefined}
            data-testid="strata-band"
            style={style}
          />
        );
      })}
    </ViewportPortal>
  );
}

/**
 * Hands the canvas' viewport controls out to the page.
 *
 * `useCanvasViewport` has to run under the provider, and the toolbar and
 * keyboard shortcuts live above it, so the controls are passed upward instead
 * of the page reaching down. Previously the page kept its *own* pan/zoom state
 * in `builderStore`, which React Flow never read — so the HUD's zoom buttons
 * and "centre this node" did nothing at all.
 */
export function ViewportBridge({
  onReady,
  fitMinZoom,
  orientation,
}: {
  onReady?: (v: CanvasViewport) => void;
  fitMinZoom?: number;
  orientation?: "vertical" | "horizontal";
}) {
  const viewport = useCanvasViewport(fitMinZoom, orientation);
  useEffect(() => {
    onReady?.(viewport);
  }, [onReady, viewport]);
  return null;
}
