import { describe, expect, it } from "vitest";
import { moveItem, parseHorizons, parseSymbols, readingTime } from "@/user/lib/summary";

describe("summary helpers", () => {
  it("moves items within bounds", () => {
    expect(moveItem(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(moveItem(["a", "b", "c"], 2, 1)).toEqual(["a", "b", "c"]);
    expect(moveItem(["a", "b", "c"], 2, -2)).toEqual(["c", "a", "b"]);
  });
  it("parses lists", () => {
    expect(parseSymbols("spy, qqq  GLD,")).toEqual(["SPY", "QQQ", "GLD"]);
    expect(parseHorizons("10, 50 x 0 200")).toEqual([10, 50, 200]);
  });
  it("describes reading time", () => {
    expect(readingTime(0.4)).toBe("under a minute to read");
    expect(readingTime(1.2)).toBe("about 1 minute to read");
    expect(readingTime(6.6)).toBe("about 7 minutes to read");
  });
});
