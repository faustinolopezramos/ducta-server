import { describe, expect, it } from "vitest";
import { errorParts } from "./errorText";

describe("errorParts", () => {
  it("has nothing to say about no error", () => {
    expect(errorParts(null)).toBeNull();
    expect(errorParts("  ")).toBeNull();
  });

  it("keeps a short error whole, with no detail to open", () => {
    expect(errorParts("Wrong basePath")).toEqual({ headline: "Wrong basePath", detail: null });
  });

  it("puts the cause first and folds Spark's plan and stack", () => {
    const text =
      "[STREAM_FAILED] Query [id = 1] terminated: Wrong basePath\n=== Streaming Query ===\nIdentifier: x\nLogical Plan:\nProject [a]\n\tat org.apache.spark.Foo.run(Foo.scala:1)";
    expect(errorParts(text)).toEqual({ headline: "[STREAM_FAILED] Query [id = 1] terminated: Wrong basePath", detail: text });
  });
});
