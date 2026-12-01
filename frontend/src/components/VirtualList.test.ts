import { describe, expect, it } from "vitest";
import { needsFill, windowRange } from "./VirtualList";

describe("windowRange", () => {
  const offsets = Array.from({ length: 300 }, (_, i) => i * 64);
  const total = 300 * 64;
  it("renders only a window of 300 rows", () => {
    const r = windowRange(offsets, total, 0, 600, 6);
    expect(r.start).toBe(0);
    expect(r.end).toBeLessThan(25);
  });
  it("follows the scroll position", () => {
    const r = windowRange(offsets, total, 64 * 100, 600, 6);
    expect(r.first).toBe(100);
    expect(r.start).toBe(94);
    expect(r.end - r.start).toBeLessThan(30);
  });
  it("clamps at the end", () => {
    const r = windowRange(offsets, total, total - 600, 600, 6);
    expect(r.end).toBe(300);
  });
});

describe("needsFill", () => {
  it("asks for more only while content is short and the length changed since the last ask", () => {
    expect(needsFill(128, 600, 2, null)).toBe(true);
    expect(needsFill(128, 600, 2, 2)).toBe(false); // last ask produced nothing: stop
    expect(needsFill(192, 600, 3, 2)).toBe(true);
    expect(needsFill(6000, 600, 100, null)).toBe(false);
    expect(needsFill(0, 600, 0, null)).toBe(false);
  });
});
