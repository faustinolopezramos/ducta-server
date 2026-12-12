import { describe, expect, it } from "vitest";
import { acrossZoom, topAnchoredViewport, topRowSpan } from "./canvasFit";

describe("topAnchoredViewport", () => {
  it("centres the graph across and starts it below the toolbars", () => {
    // 200px-wide graph at x=50, y=10, shown at 85% on a 1000px canvas.
    const v = topAnchoredViewport({ x: 50, y: 10, width: 200 }, 1000, 0.85, 72);
    expect(v.zoom).toBe(0.85);
    expect(v.x + 50 * 0.85).toBeCloseTo((1000 - 200 * 0.85) / 2); // left edge on screen
    expect(v.y + 10 * 0.85).toBeCloseTo(72); // top edge on screen
  });

  it("centres the top row when the graph is wider than the canvas", () => {
    // 3000px-wide graph from x=0; its top row spans x=2000..2400.
    const v = topAnchoredViewport({ x: 0, y: 0, width: 3000 }, 1000, 1, 40, { x: 2000, width: 400 });
    expect(v.x + 2000).toBeCloseTo((1000 - 400) / 2);
  });

  it("centres a graph only slightly wider than the canvas whole", () => {
    const v = topAnchoredViewport({ x: 0, y: 0, width: 1200 }, 1000, 1, 40, { x: 1000, width: 100 });
    expect(v.x).toBeCloseTo(-100);
  });

  it("ignores the top row when the whole graph fits across", () => {
    const v = topAnchoredViewport({ x: 0, y: 0, width: 800 }, 1000, 1, 40, { x: 600, width: 100 });
    expect(v.x).toBeCloseTo(100);
  });
});

describe("topRowSpan", () => {
  it("spans the cards whose centres sit on the topmost row", () => {
    const at = (x: number, y: number, height = 40) => ({ position: { x, y }, measured: { width: 200, height } });
    // Two inputs on top (different heights, same centre line), one card below.
    expect(topRowSpan([at(500, 0, 50), at(900, 5, 40), at(0, 200)])).toEqual({ x: 500, width: 600 });
    expect(topRowSpan([])).toBeNull();
  });
});

describe("acrossZoom", () => {
  it("goes a little below the minimum to show every column", () => {
    expect(acrossZoom(1300, 1064, 0.85)).toBeCloseTo(1000 / 1300);
  });
  it("keeps the minimum when the graph is far wider", () => {
    expect(acrossZoom(3000, 1064, 0.85)).toBe(0.85);
  });
  it("never zooms in past the minimum", () => {
    expect(acrossZoom(800, 1064, 0.85)).toBe(0.85);
  });
});
