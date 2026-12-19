import { describe, expect, it } from "vitest";
import { runProgress } from "./runProgress";

const upstream = [
  { pipeline: "bronze", nodes: ["ingest"] },
  { pipeline: "silver", nodes: ["clean"] },
];

describe("runProgress", () => {
  it("counts only this pipeline's nodes, not the ones a run ran before it", () => {
    const p = runProgress({
      nodes: [{ id: "train" }],
      states: { ingest: "success", clean: "success", train: "success" },
      upstream,
      finished: true,
    });
    expect(p).toMatchObject({ done: 1, total: 1, upstream: null });
  });

  it("says which upstream pipeline runs until this one starts", () => {
    const p = runProgress({ nodes: [{ id: "train" }], states: { ingest: "success", clean: "running" }, upstream });
    expect(p.upstream).toEqual({ pipeline: "silver", step: 2, steps: 2 });
    expect(p.done).toBe(0);
  });

  it("counts a hybrid's stream node: live while it runs, done when the run ends well", () => {
    const nodes = [{ id: "clean", kind: "batch" }, { id: "enrich", kind: "stream" }];
    const states = { clean: "success" };
    expect(runProgress({ nodes, states, streams: { enrich: { state: "active" } } })).toMatchObject({ done: 1, live: 1 });
    expect(runProgress({ nodes, states, finished: true })).toMatchObject({ done: 2, total: 2 });
  });

  it("counts a failed query as a failed node", () => {
    const p = runProgress({ nodes: [{ id: "enrich", kind: "stream" }], states: {}, streams: { enrich: { state: "failed" } } });
    expect(p).toMatchObject({ failed: 1, done: 0 });
  });
});
