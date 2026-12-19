import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { Breadcrumbs } from "./Breadcrumbs";

vi.mock("../../hooks/useProjects", () => ({
  useProjectList: () => ({ projects: [{ id: "proj-1", name: "Analytics" }], isLoading: false }),
}));

function renderAt(path: string) {
  const router = createMemoryRouter(
    [
      {
        path: "/",
        children: [
          { path: "projects", handle: { breadcrumb: () => "Projects" }, element: <Breadcrumbs /> },
          {
            path: "p/:projectId",
            children: [
              {
                index: true,
                handle: { breadcrumb: (d: any) => d?.params?.projectId ?? "Project" },
                element: <Breadcrumbs />,
              },
              {
                path: "pipelines/:pipelineId",
                handle: { breadcrumb: (d: any) => d?.params?.pipelineId ?? "Pipeline", hideTrail: true },
                element: <Breadcrumbs />,
              },
              { path: "runs", handle: { breadcrumb: () => "Runs" }, element: <Breadcrumbs /> },
            ],
          },
          { path: "workspace/quality", handle: { breadcrumb: () => "Quality" }, element: <Breadcrumbs /> },
        ],
      },
    ],
    { initialEntries: [path] },
  );
  return render(<RouterProvider router={router} />);
}

describe("Breadcrumbs", () => {
  it("renders nothing on /projects itself", () => {
    const { container } = renderAt("/projects");
    expect(container).toBeEmptyDOMElement();
  });

  it("names the project, resolved to its name, on a project page", () => {
    renderAt("/p/proj-1");
    expect(screen.getByRole("link", { name: "Analytics" })).toHaveAttribute("href", "/p/proj-1");
    expect(screen.queryByRole("link", { name: "Projects" })).toBeNull();
  });

  it("falls back to the raw id when the project isn't listed yet", () => {
    renderAt("/p/unknown-id");
    expect(screen.getByText("unknown-id")).toBeInTheDocument();
  });

  it("names a page without its own title (the pipeline canvas) after its project, with a switcher", () => {
    renderAt("/p/proj-1/pipelines/sales_etl");
    expect(screen.getByRole("link", { name: "Analytics" })).toHaveAttribute("href", "/p/proj-1");
    expect(screen.getByText("sales_etl")).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "Switch pipeline" })).toBeInTheDocument();
  });

  it("keeps a pipeline's name whole when it contains the project's id", () => {
    renderAt("/p/proj-1/pipelines/gold.proj-1_daily");
    expect(screen.getByText("gold.proj-1_daily")).toHaveAttribute("aria-current", "page");
  });

  it("stops at the project on a page that names itself in its h1", () => {
    renderAt("/p/proj-1/runs");
    expect(screen.getByRole("link", { name: "Analytics" })).toHaveAttribute("href", "/p/proj-1");
    expect(screen.queryByText("Runs")).toBeNull();
  });

  it("renders nothing on a workspace page with its own title", () => {
    const { container } = renderAt("/workspace/quality");
    expect(container).toBeEmptyDOMElement();
  });
});
