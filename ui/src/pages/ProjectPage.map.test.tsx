import { beforeAll, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { useUIStore } from "../store/uiStore";

/**
 * Project map behaviour. The map is the screen's subject, so what is asserted
 * here is exactly what made it unusable before: the pipelines have to be the
 * whole click target, and the page chrome must not be stacked above them.
 */

beforeAll(() => {
  // React Flow's jsdom setup — see DagCanvas.test.tsx for why each piece is
  // needed; without them the canvas renders an empty pane.
  class ResizeObserverMock {
    constructor(private readonly cb: ResizeObserverCallback) {}
    observe(target: Element) {
      this.cb(
        [{ target, contentRect: { width: 300, height: 160 } } as unknown as ResizeObserverEntry],
        this as unknown as ResizeObserver
      );
    }
    unobserve() {}
    disconnect() {}
  }
  globalThis.ResizeObserver = ResizeObserverMock as unknown as typeof ResizeObserver;

  if (!globalThis.DOMMatrixReadOnly) {
    class DOMMatrixReadOnlyMock {
      m22 = 1;
      constructor(readonly transform?: string) {}
    }
    // @ts-expect-error - minimal stand-in, only `m22` is read by React Flow.
    globalThis.DOMMatrixReadOnly = DOMMatrixReadOnlyMock;
  }

  Object.defineProperties(globalThis.HTMLElement.prototype, {
    offsetHeight: { get() { return parseFloat(this.style.height) || 160; } },
    offsetWidth: { get() { return parseFloat(this.style.width) || 300; } },
  });

  (globalThis.SVGElement as unknown as { prototype: Record<string, unknown> }).prototype.getBBox =
    () => ({ x: 0, y: 0, width: 300, height: 160 });
});

vi.mock("../api/queries", () => ({
  useProjectDependencies: () => ({
    data: {
      pipelines: {
        ingest: ["read_csv", "clean"],
        enrich: ["join_ref"],
      },
      edges: [{ from_pipeline: "ingest", to_pipeline: "enrich", dataset: "bronze.raw" }],
    },
    isLoading: false,
    isError: false,
  }),
  useServerProjectPipelines: () => ({
    data: { pipelines: { ingest: { type: "batch" }, enrich: { type: "streaming" } } },
  }),
  // The list view shows each pipeline's last run.
  useExecutionList: () => ({ data: { executions: [] }, isLoading: false, isError: false }),
  useStaleness: () => ({ data: [] }),
  // `ingest` lands bronze.raw from outside and hands silver.clean to `enrich`,
  // which turns it into gold.report. That is the shape the boundary is read
  // from: consumed-from-elsewhere on one side, published-for-others on the other.
  useProjectDatasets: () => ({
    data: {
      datasets: [
        {
          name: "bronze.raw",
          layer: "bronze",
          format: "csv",
          declared_in: ["input"],
          producers: [],
          consumers: [{ node: "read_csv", pipeline: "ingest" }],
        },
        {
          name: "silver.clean",
          layer: "silver",
          format: "delta",
          declared_in: ["input", "output"],
          producers: [{ node: "clean", pipeline: "ingest" }],
          consumers: [{ node: "join_ref", pipeline: "enrich" }],
        },
        {
          name: "gold.report",
          layer: "gold",
          format: "parquet",
          declared_in: ["output"],
          producers: [{ node: "join_ref", pipeline: "enrich" }],
          consumers: [],
        },
      ],
    },
    isLoading: false,
    isError: false,
  }),
}));

vi.mock("../api/mutations", () => ({
  useCreatePipeline: () => ({ mutate: vi.fn(), isPending: false }),
  useDeletePipeline: () => ({ mutate: vi.fn(), isPending: false }),
  useCancelExecution: () => ({ mutate: vi.fn(), isPending: false, variables: undefined }),
  apiErrorMessage: (_err: unknown, fallback: string) => fallback,
}));

vi.mock("../hooks/useProjects", () => ({
  useProjectList: () => ({ projects: [{ id: "batch", name: "Batch project" }], isLoading: false }),
  useProjectPipelines: () => ({
    pipelines: [
      { id: "ingest", name: "ingest", nodes: [], active: true },
      { id: "enrich", name: "enrich", nodes: [], active: true },
    ],
    raw: { pipelines: { ingest: { type: "batch" }, enrich: { type: "streaming" } } },
    isLoading: false,
    error: null,
  }),
}));

vi.mock("../hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("../api/aiApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/aiApi")>()),
  useAIDocsGaps: () => ({ data: undefined }),
}));
vi.mock("../hooks/useProjectProblems", () => ({
  useProjectProblems: () => ({ problems: [], isChecking: false }),
}));

// Imported after the mocks so the component picks them up.
const { ProjectPage } = await import("./ProjectPage");

function renderMap() {
  return render(
    <MemoryRouter initialEntries={["/p/batch"]}>
      <Routes>
        <Route path="/p/:projectId" element={<ProjectPage />} />
        <Route path="/p/:projectId/pipelines/:pipelineId" element={<div>pipeline workspace</div>} />
      </Routes>
    </MemoryRouter>
  );
}

describe("Project map", () => {
  it("gives every pipeline a card that is itself the way in", async () => {
    renderMap();
    // One accessible button per pipeline, named for what clicking it does.
    expect(await screen.findByRole("button", { name: "Open pipeline ingest, 2 nodes" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open pipeline enrich, 1 node" })).toBeTruthy();
  });

  it("opens the pipeline when the card itself is clicked", async () => {
    renderMap();
    const card = await screen.findByRole("button", { name: "Open pipeline ingest, 2 nodes" });
    // `click` rather than userEvent: the full pointer sequence reaches React
    // Flow's d3-zoom pan handler, which reads `event.view.document` and throws
    // in jsdom. The card's own handler is a plain click.
    fireEvent.click(card);
    expect(await screen.findByText("pipeline workspace")).toBeTruthy();
  });

  const sidesOf = (root: Element) =>
    [...root.querySelectorAll(".supernode-boundary-side")].map((el) => ({
      label: el.querySelector(".supernode-boundary-label")!.textContent,
      // The glyph is its own span, so read the name without it — what the
      // glyph encodes is asserted in DatasetChip.test.tsx.
      datasets: [...el.querySelectorAll(".supernode-dataset")].map((d) => d.lastChild?.textContent?.trim()),
    }));

  it("lists each pipeline's inputs and outputs on its card in a small project", async () => {
    // What you need to know about a pipeline at project altitude is its
    // interface with the rest of the project: what it reads from outside and
    // what it publishes. Two pipelines leave room to say it on the card.
    useUIStore.setState({ mapDensity: "auto" });
    renderMap();
    const card = await screen.findByRole("button", { name: "Open pipeline ingest, 2 nodes" });
    expect(sidesOf(card)).toEqual([
      { label: "Reads", datasets: ["bronze.raw"] },
      { label: "Publishes", datasets: ["silver.clean"] },
    ]);
    // The node names are not on the map.
    expect(screen.queryByText("read_csv")).toBeNull();
    // The card already says it all: no focus panel.
    fireEvent.focus(card);
    expect(screen.queryByRole("complementary", { name: "Pipeline ingest" })).toBeNull();
  });

  it("counts them on compact cards and lists them in full on focus", async () => {
    // Compact is what a large project gets on auto; chosen here directly.
    useUIStore.setState({ mapDensity: "compact" });
    renderMap();
    const card = await screen.findByRole("button", { name: "Open pipeline ingest, 2 nodes" });
    expect(card.textContent).toContain("1 in · 1 out");
    expect(card.querySelector(".supernode-boundary")).toBeNull();

    fireEvent.focus(card);
    const panel = await screen.findByRole("complementary", { name: "Pipeline ingest" });
    expect(sidesOf(panel)).toEqual([
      { label: "Reads", datasets: ["bronze.raw"] },
      { label: "Publishes", datasets: ["silver.clean"] },
    ]);
    fireEvent.blur(card);
    expect(screen.queryByRole("complementary", { name: "Pipeline ingest" })).toBeNull();
    useUIStore.setState({ mapDensity: "auto" });
  });

  it("switches between datasets on cards and counts from the map's controls", async () => {
    useUIStore.setState({ mapDensity: "auto" });
    renderMap();
    const toggle = await screen.findByRole("button", { name: "Hide datasets on cards" });
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(toggle);
    expect(useUIStore.getState().mapDensity).toBe("compact");
    expect(await screen.findByRole("button", { name: "Show datasets on cards" })).toBeTruthy();
    useUIStore.setState({ mapDensity: "auto" });
  });

  it("spends no vertical room on page chrome above the map", async () => {
    const { container } = renderMap();
    await screen.findByRole("button", { name: "Open pipeline ingest, 2 nodes" });
    // The title, the id/count meta line and the section heading used to sit
    // between the header and the canvas, leaving the graph a band.
    // The header's "Pipelines" is the page's only heading.
    expect(container.querySelectorAll("h1")).toHaveLength(1);
    expect(container.querySelector("h2")).toBeNull();
    expect(container.querySelector(".project-intro")).toBeNull();
    expect(container.querySelector(".project-page--map")).not.toBeNull();
  });

  it("keeps the list view reachable from the map", async () => {
    renderMap();
    await userEvent.click(await screen.findByRole("button", { name: /List/ }));
    expect(screen.getByRole("heading", { level: 2, name: "Batch project" })).toBeTruthy();
  });
});
