/**
 * Room around the graph when framing it, in screen pixels: the zoom controls
 * sit over the bottom, so a fraction of the graph's size left the last cards
 * under them. The top needs only a margin: the toolbars are in the page's bar.
 */
export const FIT_PADDING = { top: "40px", right: "40px", bottom: "112px", left: "40px" } as const;
/** Where the top of a graph too tall to frame starts. */
export const FIT_TOP_PX = 40;
/** Never zoom past 1:1 when framing — the cards are designed at a size. */
export const FIT_MAX_ZOOM = 1;
/**
 * A band's label sits above its first card, outside the bounds the fit measures
 * (nodes only) — without this room the top band's label landed under the toolbar.
 */
export const FIT_BAND_LABEL_PX = 40;

/**
 * Below this a pipeline's cards cannot be read (a 3-node pipeline was framed at
 * 60%): the pipeline canvas never fits smaller and shows a tall graph from its
 * top, to scroll, instead.
 */
export const PIPELINE_FIT_MIN_ZOOM = 0.85;

/** How far below the readable minimum a fit may go to show a graph's whole width. */
const ACROSS_GRACE = 0.8;
const ACROSS_SIDE_PX = 32;

/**
 * The zoom for a graph too tall to fit whole: the readable minimum, or a little
 * less when that is all it takes to show every column (a card cut at each edge
 * reads worse than slightly smaller text).
 */
export function acrossZoom(boundsWidth: number, width: number, minZoom: number): number {
  const fits = (width - 2 * ACROSS_SIDE_PX) / boundsWidth;
  return fits >= minZoom * ACROSS_GRACE ? Math.min(fits, minZoom) : minZoom;
}

/** How much wider than the canvas a graph is before it opens on its start rather than centred. */
const START_ANCHOR_RATIO = 1.5;

/**
 * The viewport that shows `bounds` at `zoom` from its top, centred across a
 * canvas `width` wide. When the graph is wider than the canvas, centring it
 * whole opened on its middle, away from where the flow starts; `start` (the
 * span of the top row, see `topRowSpan`) is centred instead.
 */
export function topAnchoredViewport(
  bounds: { x: number; y: number; width: number },
  width: number,
  zoom: number,
  topPx: number = FIT_TOP_PX,
  start?: { x: number; width: number } | null,
): { x: number; y: number; zoom: number } {
  // Only slightly wider: centred whole, both sides cut a little. Much wider:
  // the start of the flow.
  const across = start && bounds.width * zoom > width * START_ANCHOR_RATIO ? start : bounds;
  return { zoom, x: (width - across.width * zoom) / 2 - across.x * zoom, y: topPx - bounds.y * zoom };
}

/**
 * Where a graph too big to frame opens: down the page, on its top row (where
 * the flow starts); left to right, on its first column, at the canvas' left
 * margin. The result is the `start` span `topAnchoredViewport` centres.
 */
export function startSpan(
  nodes: Parameters<typeof topRowSpan>[0],
  bounds: { x: number },
  width: number,
  zoom: number,
  orientation: "vertical" | "horizontal" = "vertical",
): { x: number; width: number } | null {
  if (orientation === "vertical") return topRowSpan(nodes);
  // A span exactly the canvas' width, starting one margin before the graph.
  return { x: bounds.x - FIT_TOP_PX / zoom, width: width / zoom };
}

/** Within this many flow pixels of the topmost card's centre, a card is on the top row. */
const TOP_ROW_SLACK = 24;

/** The horizontal span of the graph's top row: the cards a top-down flow starts from. */
export function topRowSpan(
  nodes: ReadonlyArray<{ position: { x: number; y: number }; measured?: { width?: number; height?: number } }>,
): { x: number; width: number } | null {
  if (nodes.length === 0) return null;
  const centreY = (n: (typeof nodes)[number]) => n.position.y + (n.measured?.height ?? 0) / 2;
  const top = Math.min(...nodes.map(centreY));
  const row = nodes.filter((n) => centreY(n) <= top + TOP_ROW_SLACK);
  const left = Math.min(...row.map((n) => n.position.x));
  const right = Math.max(...row.map((n) => n.position.x + (n.measured?.width ?? 0)));
  return { x: left, width: right - left };
}
