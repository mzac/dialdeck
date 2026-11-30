import { describe, expect, it } from "vitest";
import { buildLayout, buildOutput, getBits, parseInput, quirkFor, type HidCollection, type HidState } from "./hidTelephony";

const T = (id: number) => (0x0b << 16) | id;
const L = (id: number) => (0x08 << 16) | id;

// Fixture shaped like a Jabra Evolve: report 1 input = hook, mute, flash + 5 pad bits; report 2 output = off-hook, ring, mute LEDs.
const jabra: HidCollection[] = [
  {
    usagePage: 0x0b,
    usage: 5,
    inputReports: [
      {
        reportId: 1,
        items: [
          { usages: [T(0x20), T(0x2f), T(0x21)], reportSize: 1, reportCount: 3 },
          { isConstant: true, reportSize: 1, reportCount: 5 },
        ],
      },
    ],
    outputReports: [
      {
        reportId: 2,
        items: [
          { usages: [L(0x17), L(0x18), L(0x09)], reportSize: 1, reportCount: 3 },
          { isConstant: true, reportSize: 1, reportCount: 5 },
        ],
      },
    ],
  },
];
// Poly-like: no report IDs, hook bit 0, mute bit 3, output LEDs from a usage range (no mute LED).
const poly: HidCollection[] = [
  {
    usagePage: 0x0b,
    inputReports: [
      {
        items: [
          { usages: [T(0x20)], reportSize: 1, reportCount: 1 },
          { isConstant: true, reportSize: 1, reportCount: 2 },
          { usages: [T(0x2f)], reportSize: 1, reportCount: 1 },
          { isConstant: true, reportSize: 1, reportCount: 4 },
        ],
      },
    ],
    children: [
      {
        outputReports: [
          {
            items: [
              { isRange: true, usageMinimum: L(0x17), usageMaximum: L(0x18), reportSize: 1, reportCount: 2 },
              { isConstant: true, reportSize: 1, reportCount: 6 },
            ],
          },
        ],
      },
    ],
  },
];
const idle: HidState = { hook: false, mute: false };

describe("hid telephony", () => {
  it("reads bits", () => {
    expect(getBits(new Uint8Array([0b0000_0100]), 2, 1)).toBe(1);
    expect(getBits(new Uint8Array([0xff, 0x01]), 4, 8)).toBe(0x1f);
    expect(getBits(new Uint8Array([]), 0, 1)).toBe(0);
  });

  it("Jabra: hook level, mute press, flash", () => {
    const layout = buildLayout(jabra);
    const q = quirkFor(0x0b0e);
    let r = parseInput(layout, 1, new Uint8Array([0b001]), idle, q);
    expect(r.events).toEqual([{ type: "hook", offHook: true }]);
    r = parseInput(layout, 1, new Uint8Array([0b001]), r.state, q);
    expect(r.events).toEqual([]);
    r = parseInput(layout, 1, new Uint8Array([0b011]), r.state, q);
    expect(r.events).toEqual([{ type: "mutePress" }]);
    r = parseInput(layout, 1, new Uint8Array([0b100]), r.state, q);
    expect(r.events).toEqual([{ type: "hook", offHook: false }, { type: "flash" }]);
  });

  it("Poly-like: level mute and no report id", () => {
    const layout = buildLayout(poly);
    const r = parseInput(layout, 0, new Uint8Array([0b1001]), idle, { name: "x", muteMode: "level", hookMode: "level" });
    expect(r.events).toEqual([{ type: "hook", offHook: true }, { type: "mute", muted: true }]);
    expect(r.state).toEqual({ hook: true, mute: true });
  });

  it("toggle hook mode flips on each press", () => {
    const layout = buildLayout(jabra);
    const q = { name: "x", muteMode: "toggle" as const, hookMode: "toggle" as const };
    let r = parseInput(layout, 1, new Uint8Array([1]), idle, q);
    expect(r.events).toEqual([{ type: "hook", offHook: true }]);
    r = parseInput(layout, 1, new Uint8Array([0]), r.state, q);
    expect(r.events).toEqual([]);
    r = parseInput(layout, 1, new Uint8Array([1]), r.state, q);
    expect(r.events).toEqual([{ type: "hook", offHook: false }]);
  });

  it("stale state: after the app resyncs to on-hook the next hook press reads as off-hook", () => {
    const layout = buildLayout(jabra);
    const q = quirkFor(0x0b0e);
    const live = parseInput(layout, 1, new Uint8Array([1]), idle, q).state;
    expect(live.hook).toBe(true);
    const resynced: HidState = { hook: false, mute: false };
    expect(parseInput(layout, 1, new Uint8Array([1]), resynced, q).events).toEqual([{ type: "hook", offHook: true }]);
    expect(parseInput(layout, 1, new Uint8Array([1]), live, q).events).toEqual([]);
  });

  it("ignores unknown report ids", () => {
    expect(parseInput(buildLayout(jabra), 9, new Uint8Array([7]), idle).events).toEqual([]);
  });

  it("builds LED output reports", () => {
    expect(buildOutput(buildLayout(jabra), { offHook: true, ring: false, mute: true })).toEqual([{ reportId: 2, data: new Uint8Array([0b101]) }]);
    expect(buildOutput(buildLayout(poly), { offHook: false, ring: true, mute: true })).toEqual([{ reportId: 0, data: new Uint8Array([0b10]) }]);
  });

  it("knows the vendors", () => {
    expect(quirkFor(0x0b0e).name).toBe("Jabra");
    expect(quirkFor(0x047f).name).toBe("Poly");
    expect(quirkFor(0x6993).name).toBe("Yealink");
    expect(quirkFor(1).name).toBe("Generic");
  });
});
