import { describe, expect, it } from "vitest";
import type { UIMatch } from "react-router-dom";
import { documentTitle } from "./useDocumentTitle";

const match = (pathname: string, params: Record<string, string>, breadcrumb?: (m: UIMatch) => string) =>
  ({ id: pathname, pathname, params, data: undefined, loaderData: undefined, handle: breadcrumb ? { breadcrumb } : undefined }) as unknown as UIMatch;

describe("documentTitle", () => {
  it("names the page and its project", () => {
    const m = match("/p/shop/pipelines/silver.clean", { projectId: "shop", pipelineId: "silver.clean" }, (x) => x.params.pipelineId!);
    expect(documentTitle([match("/", {}), m])).toBe("silver.clean · shop · Ducta");
  });
  it("names a page outside any project, and the app alone when no page says its name", () => {
    expect(documentTitle([match("/workspace/git", {}, () => "Git")])).toBe("Git · Ducta");
    expect(documentTitle([match("/login", {})])).toBe("Ducta");
  });
});
