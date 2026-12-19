import { describe, expect, it } from "vitest";
import { itemsFromPipelineYaml } from "./pipelineGraph";

describe("itemsFromPipelineYaml", () => {
  it("draws the nodes of a pipeline file, wired by data", () => {
    const items = itemsFromPipelineYaml(
      `nodes:
  silver.a:
    run: src.m:a
    inputs: {df: bronze.x}
    outputs: [silver.a]
  silver.b:
    run: src.m:b
    inputs: [silver.a]
    outputs: [silver.b]
`,
      "silver.clean",
    )!;
    expect(items.map((i) => i.id)).toEqual(["silver.a", "silver.b"]);
    expect(items[1].dependsOn).toEqual(["silver.a"]);
    expect(items[0].inputs!.map((p) => p.name)).toEqual(["bronze.x"]);
  });
  it("wires a stream node by its endpoints, its lookups and what it runs after", () => {
    const items = itemsFromPipelineYaml(
      `type: hybrid
nodes:
  clean:
    outputs: [silver.customers]
  check:
    outputs: [silver.checks]
  enrich:
    kind: stream
    after: [check]
    stream:
      input: {format: file_stream, options: {path: seed/orders}}
      lookups: {customers: silver.customers}
      output: {format: delta, path: "\${paths.output}/\${env}/gold/orders"}
`,
      "orders.hybrid",
      { "gold/orders": "gold.orders" },
    )!;
    const enrich = items.find((i) => i.id === "enrich")!;
    expect(enrich.kind).toBe("stream");
    expect(enrich.inputs!.map((p) => p.name)).toEqual(["seed/orders", "silver.customers"]);
    expect(enrich.outputs).toEqual([{ id: "enrich:out:gold.orders", name: "gold.orders", format: "delta" }]);
    expect([...enrich.dependsOn].sort()).toEqual(["check", "clean"]);
  });
  it("is null for something that is not a pipeline", () => {
    expect(itemsFromPipelineYaml("::: not yaml", "p")).toBeNull();
    expect(itemsFromPipelineYaml("a: 1", "p")).toBeNull();
  });
});
