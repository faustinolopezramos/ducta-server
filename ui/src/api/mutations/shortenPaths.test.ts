import { describe, it, expect } from "vitest";
import { shortenPaths } from "./errors";

describe("shortenPaths", () => {
  it("keeps only the last segment of a quoted absolute path", () => {
    expect(
      shortenPaths("No quality reports found for run_id 'e11' in workspace '/Users/ana/Desktop/demo/projects/detect_fraud'"),
    ).toBe("No quality reports found for run_id 'e11' in workspace '…/detect_fraud'");
  });

  it("handles unquoted home paths", () => {
    expect(shortenPaths("missing /home/ci/work/data.csv")).toBe("missing …/data.csv");
  });

  it("leaves relative paths and plain text alone", () => {
    expect(shortenPaths("pipelines/silver.yaml not found")).toBe("pipelines/silver.yaml not found");
  });
});
