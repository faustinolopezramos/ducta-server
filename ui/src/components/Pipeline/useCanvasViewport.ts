import { useCallback } from "react";
import { getViewportForBounds, useReactFlow, useStoreApi } from "@xyflow/react";
import { FIT_MAX_ZOOM, FIT_PADDING, acrossZoom, startSpan, topAnchoredViewport } from "./canvasFit";

/** How long a programmatic viewport move takes, in ms. */
const PAN_DURATION = 220;

export interface CanvasViewport {
  /**
   * Bring a node to the middle of the canvas, optionally offset (screen pixels):
   * a positive `offsetX` moves it left, a positive `offsetY` moves it up.
   */
  centerOnNode: (id: string, offsetX?: number, offsetY?: number) => void;
  /**
   * Frame the graph. By default never below the canvas' readable minimum (it
   * then shows the graph from the top); `whole` frames all of it regardless,
   * for overviews whose cards still read when small (the project map).
   */
  fitCanvas: (opts?: { whole?: boolean }) => void;
  zoomIn: () => void;
  zoomOut: () => void;
  /** Back to 100%, around the middle of the view. */
  resetZoom: () => void;
}

/**
 * Viewport control for the DAG canvas.
 *
 * Must be called under a `DagCanvasProvider`. React Flow owns the transform, so
 * this delegates to it rather than keeping a parallel scale/offset of its own:
 * the previous `useCanvasPanZoom` wrote pan and zoom into `builderStore`, which
 * nothing applied to the DOM after the React Flow migration, and looked up
 * cards by `[data-node-id]` when React Flow renders `data-id` — so centring a
 * node, fitting the graph and the HUD's zoom buttons were all silent no-ops.
 */
export function useCanvasViewport(
  fitMinZoom?: number,
  orientation: "vertical" | "horizontal" = "vertical",
): CanvasViewport {
  const flow = useReactFlow();
  const store = useStoreApi();

  const centerOnNode = useCallback(
    (id: string, offsetX = 0) => {
      const node = flow.getNode(id);
      if (!node) return;
      const { x, y } = node.position;
      const width = node.measured?.width ?? 0;
      const height = node.measured?.height ?? 0;
      // `offsetX` shifts the node away from an opening drawer. It is in screen
      // pixels, so it has to be divided back out by the current zoom.
      const zoom = flow.getZoom();
      flow.setCenter(x + width / 2 - offsetX / zoom, y + height / 2, {
        zoom,
        duration: PAN_DURATION,
      });
    },
    [flow]
  );

  const fitCanvas = useCallback((opts?: { whole?: boolean }) => {
    // The Fit button frames like the first view does: never below the canvas'
    // readable minimum (it used to ignore it and shrink the graph to fit whole).
    if (fitMinZoom && !opts?.whole) {
      const { width, height } = store.getState();
      const bounds = flow.getNodesBounds(flow.getNodes());
      const whole = getViewportForBounds(bounds, width, height, 0.2, FIT_MAX_ZOOM, FIT_PADDING);
      if (whole.zoom < fitMinZoom) {
        const zoom = acrossZoom(bounds.width, width, fitMinZoom);
        const start = startSpan(flow.getNodes(), bounds, width, zoom, orientation);
        void flow.setViewport(topAnchoredViewport(bounds, width, zoom, undefined, start), { duration: PAN_DURATION });
        return;
      }
    }
    flow.fitView({ padding: FIT_PADDING, maxZoom: FIT_MAX_ZOOM, duration: PAN_DURATION });
  }, [flow, store, fitMinZoom, orientation]);

  const zoomIn = useCallback(() => flow.zoomIn({ duration: PAN_DURATION }), [flow]);
  const zoomOut = useCallback(() => flow.zoomOut({ duration: PAN_DURATION }), [flow]);
  const resetZoom = useCallback(() => flow.zoomTo(1, { duration: PAN_DURATION }), [flow]);

  return { centerOnNode, fitCanvas, zoomIn, zoomOut, resetZoom };
}
