import { describe, expect, it } from "vitest";
import { pipelineTypeLabel, typeCounts } from "./pipelineType";

describe("pipeline types", () => {
  it("names each kind, ML in capitals, and an undeclared one as batch", () => {
    expect(["batch", "streaming", "hybrid", "ml", undefined].map(pipelineTypeLabel)).toEqual(["Batch", "Streaming", "Hybrid", "ML", "Batch"]);
  });
  it("sums a project up by kind", () => {
    expect(typeCounts({ a: "ml", b: "batch", c: "batch", d: "hybrid" })).toBe("2 batch · 1 hybrid · 1 ML");
    expect(typeCounts(undefined)).toBe("");
  });
});
