import { describe, expect, it } from "vitest";
import { DEFAULT_STYLE, effectiveMode, escalationGain, parsePattern, pickLastCall, ringOverrideFor, ringsAt, setRingOverride } from "./ringStyle";

const at = (h: number, m = 0) => new Date(2026, 0, 5, h, m);

describe("ring schedule", () => {
  it("rings any time without a schedule and never when switched off", () => {
    expect(ringsAt(DEFAULT_STYLE, at(3))).toBe(true);
    expect(ringsAt({ ...DEFAULT_STYLE, ringHere: false }, at(12))).toBe(false);
    expect(effectiveMode({ ...DEFAULT_STYLE, ringHere: false, ringMode: "flash" }, at(12))).toBe("silent");
  });
  it("is silent outside the window, including overnight windows", () => {
    const day = { ...DEFAULT_STYLE, schedule: true, from: "08:00", to: "18:00" };
    expect(ringsAt(day, at(7, 59))).toBe(false);
    expect(ringsAt(day, at(8))).toBe(true);
    expect(ringsAt(day, at(18))).toBe(false);
    const night = { ...day, from: "22:00", to: "06:00" };
    expect(ringsAt(night, at(23))).toBe(true);
    expect(ringsAt(night, at(5, 59))).toBe(true);
    expect(ringsAt(night, at(12))).toBe(false);
  });
  it("keeps the chosen mode inside the window", () => {
    expect(effectiveMode({ ...DEFAULT_STYLE, ringMode: "vibrate" }, at(12))).toBe("vibrate");
  });
});

describe("escalation", () => {
  it("ramps 20% to 100% over 6 seconds", () => {
    expect(escalationGain(0)).toBeCloseTo(0.2);
    expect(escalationGain(3000)).toBeCloseTo(0.6);
    expect(escalationGain(6000)).toBe(1);
    expect(escalationGain(60000)).toBe(1);
  });
});

describe("ring override", () => {
  it("returns the hook's answer, ignores errors and can be removed", () => {
    const call = { id: "1", remote: "100" };
    expect(ringOverrideFor(call)).toEqual({});
    setRingOverride(() => ({ pattern: "200,100", silent: false, ringtone: "builtin:x" }));
    expect(ringOverrideFor(call)).toEqual({ pattern: "200,100", silent: false, ringtone: "builtin:x" });
    setRingOverride(() => {
      throw new Error("boom");
    });
    expect(ringOverrideFor(call)).toEqual({});
    setRingOverride(null);
    expect(ringOverrideFor(call)).toEqual({});
  });
  it("parses vibration patterns defensively", () => {
    expect(parsePattern("200, 100,200")).toEqual([200, 100, 200]);
    expect(parsePattern("abc")).toBeUndefined();
    expect(parsePattern("99999")).toBeUndefined();
    expect(parsePattern(undefined)).toBeUndefined();
  });
});

describe("last call", () => {
  const rows = [
    { remote_number: "1002", started_at: 3, seconds: 0, disposition: null },
    { remote_number: "+441632960002", started_at: 2, seconds: 240, disposition: "answered" },
    { remote_number: "1002", started_at: 1, seconds: 5, disposition: "answered" },
  ];
  it("matches on the last digits and skips calls still in progress", () => {
    expect(pickLastCall(rows, "01632 960002")?.started_at).toBe(2);
    expect(pickLastCall(rows, "1002")?.started_at).toBe(1);
    expect(pickLastCall(rows, "555")).toBeUndefined();
    expect(pickLastCall(rows, "")).toBeUndefined();
  });
});
