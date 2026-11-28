import { describe, expect, it } from "vitest";
import { DEFAULT_PREFS, needsHangupConfirm, parseMarks, sanitize } from "./incallPrefs";

describe("incall prefs", () => {
  it("sanitizes junk", () => {
    expect(sanitize(null)).toEqual(DEFAULT_PREFS);
    const p = sanitize({ chimes: [30, "10", 10, -1, 0, "x", 9999], guardMin: -3, postCall: "weird", holdBeep: false });
    expect(p.chimes).toEqual([10, 30]);
    expect(p.guardMin).toBe(10);
    expect(p.postCall).toBe("off");
    expect(p.holdBeep).toBe(false);
  });
  it("parses minute marks", () => {
    expect(parseMarks("30, 10 min; 10")).toEqual([10, 30]);
    expect(parseMarks("")).toEqual([]);
  });
  it("guard rule", () => {
    const on = { ...DEFAULT_PREFS, guard: true, guardMin: 5 };
    expect(needsHangupConfirm(DEFAULT_PREFS, 9999, true)).toBe(false);
    expect(needsHangupConfirm(on, 100, false)).toBe(false);
    expect(needsHangupConfirm(on, 300, false)).toBe(true);
    expect(needsHangupConfirm(on, 1, true)).toBe(true);
    expect(needsHangupConfirm({ ...on, guardMin: 0 }, 0, false)).toBe(true);
  });
});
