import { describe, expect, it } from "vitest";
import { resolveDensity } from "./graphDensity";

describe("resolveDensity", () => {
  it("is detailed below the threshold and compact from it, on auto", () => {
    expect(resolveDensity("auto", 8, 9)).toBe("detailed");
    expect(resolveDensity("auto", 9, 9)).toBe("compact");
  });

  it("follows the viewer's choice whatever the size", () => {
    expect(resolveDensity("detailed", 50, 9)).toBe("detailed");
    expect(resolveDensity("compact", 2, 9)).toBe("compact");
  });
});
