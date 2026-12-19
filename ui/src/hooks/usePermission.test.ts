import { describe, expect, it } from "vitest";
import { hasPermission, permissionsIn, requiresPermission } from "./usePermission";

describe("hasPermission", () => {
  it("grants a permission the user has", () => {
    expect(hasPermission(["project.read", "pipeline.read"], "project.read")).toBe(true);
  });

  it("refuses one the user lacks", () => {
    expect(hasPermission(["project.read"], "pipeline.execute")).toBe(false);
  });

  it("lets the admin wildcard grant everything", () => {
    expect(hasPermission(["*"], "model.delete")).toBe(true);
  });

  it("refuses everything until the user has loaded", () => {
    expect(hasPermission(undefined, "project.read")).toBe(false);
  });

  it("names the missing permission for the tooltip", () => {
    expect(requiresPermission("git.write")).toBe("Requires the 'git.write' permission");
  });
});

describe("permissionsIn", () => {
  const ana = {
    id: "u1", username: "ana", email: "a@x", roles: ["member"], permissions: ["workspace.read"],
    project_permissions_by_id: { sales: ["workspace.read", "pipeline.write"] },
  };

  it("adds what a role in the open project allows", () => {
    expect(hasPermission(permissionsIn(ana, "sales"), "pipeline.write")).toBe(true);
  });

  it("adds nothing in another project, or outside any", () => {
    expect(hasPermission(permissionsIn(ana, "finance"), "pipeline.write")).toBe(false);
    expect(hasPermission(permissionsIn(ana, null), "pipeline.write")).toBe(false);
  });
});
