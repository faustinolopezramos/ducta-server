import { describe, expect, it } from "vitest";
import { defines, parseRun, withStub } from "./functionStub";

describe("function stubs", () => {
  it("reads module.path:function as a file and a function", () => {
    expect(parseRun("src.silver:clean_orders")).toEqual({ file: "src/silver.py", fn: "clean_orders" });
    expect(parseRun("not a run")).toBeNull();
  });

  it("adds a function that returns its first input, after what the module has", () => {
    const out = withStub("import pandas as pd\n\n\ndef other(df):\n    return df\n", "clean_orders", ["orders"]);
    expect(out).toBe(
      'import pandas as pd\n\n\ndef other(df):\n    return df\n\n\ndef clean_orders(orders, **kwargs):\n    """Returns its input unchanged until you write this step."""\n    return orders\n',
    );
    expect(defines(out, "clean_orders")).toBe(true);
  });

  it("starts a new module with the function, and leaves one that exists alone", () => {
    expect(withStub("", "f", [])).toMatch(/^def f\(\*\*kwargs\):\n/);
    const has = "def clean_orders(orders):\n    return orders.dropna()\n";
    expect(withStub(has, "clean_orders", ["orders"])).toBe(has);
    expect(defines("    def clean_orders(x):", "clean_orders")).toBe(false); // a method, not the module's
  });
});
