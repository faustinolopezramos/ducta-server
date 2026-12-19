import { describe, expect, it } from "vitest";
import {
  aliasFor,
  datasetsToConnect,
  moduleOf,
  nodeNameError,
  outputNameError,
  plainServerError,
  proposalFor,
  runError,
  wouldCycle,
} from "./canvasEdits";

describe("canvas edit rules", () => {
  const parents = new Map([
    ["c", ["b"]],
    ["b", ["a"]],
  ]);

  it("refuses a connection that would close a loop", () => {
    expect(wouldCycle("c", "a", parents)).toBe(true); // a already feeds c
    expect(wouldCycle("a", "c", parents)).toBe(false);
    expect(wouldCycle("a", "a", parents)).toBe(true);
  });

  it("connects only what is not read yet", () => {
    expect(datasetsToConnect(["x", "y"], ["x"])).toEqual(["y"]);
    expect(datasetsToConnect(["x"], ["x"])).toEqual([]);
  });

  it("checks names and run targets", () => {
    expect(nodeNameError("silver.clean_2", new Set())).toBeNull();
    expect(nodeNameError("2bad", new Set())).toMatch(/Start with/);
    expect(nodeNameError("a", new Set(["a"]))).toMatch(/already exists/);
    expect(runError("src.silver:clean")).toBeNull();
    expect(runError("src.silver.clean")).toMatch(/module.path:function/);
  });
});

describe("names derived for new nodes", () => {
  it("names an input after its dataset, as the server does", () => {
    expect(aliasFor("silver.education.student_cleaned")).toBe("student_cleaned");
    expect(aliasFor("x.2021")).toBe("_2021");
  });
  it("turns a file into its module", () => {
    expect(moduleOf("src/silver.py")).toBe("src.silver");
    expect(moduleOf("src/pkg/__init__.py")).toBe("src.pkg");
  });
});

import { datasetForParam, suggestNodeName } from "./canvasEdits";

describe("dropping a function on the canvas", () => {
  it("names the node after the module's layer and the function", () => {
    expect(suggestNodeName("src.silver:clean_orders")).toBe("silver.clean_orders");
    expect(suggestNodeName("pipelines.gold.agg:summarise")).toBe("agg.summarise");
  });
  it("reads the dataset its first parameter names", () => {
    const ds = ["bronze.sales.orders", "bronze.sales.customers"];
    expect(datasetForParam("orders", ds)).toBe("bronze.sales.orders");
    expect(datasetForParam("df", ds)).toBeUndefined();
  });
});

describe("outputNameError", () => {
  it("takes a layer.folder.table name, or a dataset the catalog already has", () => {
    expect(outputNameError("silver.orders.orders_clean", [])).toBeNull();
    expect(outputNameError("silver.orders_clean", ["silver.orders_clean"])).toBeNull();
    expect(outputNameError("", [])).toBeNull();
  });

  it("says what a new name should look like", () => {
    expect(outputNameError("silver.orders_clean", [])).toBe(
      "A new dataset is named layer.folder.table, e.g. silver.orders.orders_clean",
    );
    expect(outputNameError("a.b.c.d", [])).toMatch(/e\.g\. a\.b\.d$/);
  });
});

describe("plainServerError", () => {
  it("drops the file:line the server points at", () => {
    expect(
      plainServerError(
        "The change would leave the project invalid: catalog.yaml:12 — silver.x has no 'path' and its name is not schema.sub_folder.table",
      ),
    ).toBe("silver.x has no 'path' and its name is not schema.sub_folder.table");
  });
});

describe("proposalFor", () => {
  it("names a pipeline, a node, a three-part output and a function after the data", () => {
    expect(proposalFor("sources.orders")).toEqual({
      pipeline: "silver.orders",
      node: "silver.clean_orders",
      output: "silver.orders.orders_clean",
      run: "src.silver:clean_orders",
      alias: "orders",
    });
    expect(outputNameError(proposalFor("sources.Big-Sales").output, [])).toBeNull();
  });
});
