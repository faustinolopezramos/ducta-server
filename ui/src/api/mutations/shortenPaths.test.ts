import { describe, it, expect } from "vitest";
import { apiErrorMessage, shortenPaths } from "./errors";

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

describe("apiErrorMessage", () => {
  it("adds what is wrong when the server lists it", () => {
    const error = {
      response: { status: 400, data: { error: "VALIDATION_ERROR", message: "Pipeline 'x' cannot be saved", detail: { problems: ["['active'] are not pipeline settings"] } } },
    };
    expect(apiErrorMessage(error)).toBe("Pipeline 'x' cannot be saved: ['active'] are not pipeline settings");
  });

  it("reads the problems of a route's HTTPException (the server's HTTP_ERROR shape)", () => {
    const error = {
      response: { status: 422, data: { error: "HTTP_ERROR", message: "The request has problems", detail: { problems: ["a is missing", "b is late"] } } },
    };
    expect(apiErrorMessage(error)).toBe("The request has problems: a is missing; b is late");
  });
});
