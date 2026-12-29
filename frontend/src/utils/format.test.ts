import { describe, expect, it } from "vitest";
import { pct, score, unsupportedFiles } from "./format";

describe("formatting", () => {
  it("shows N/A rather than inventing a number", () => {
    expect(pct(null)).toBe("N/A");
    expect(score(undefined)).toBe("N/A");
    expect(pct(0)).toBe("0.0%");
    expect(pct(0.9234)).toBe("92.3%");
  });
  it("flags unsupported uploads before submission", () => {
    expect(unsupportedFiles(["a.CSV", "b.json", "c.pdf", "d"])).toEqual(["c.pdf", "d"]);
  });
});
