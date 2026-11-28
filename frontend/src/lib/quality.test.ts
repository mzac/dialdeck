import { describe, expect, it } from "vitest";
import { mosBand, mosFromMetrics, QualityTracker } from "./quality";

describe("mosFromMetrics", () => {
  it("is near the top on a clean link", () => {
    expect(mosFromMetrics(20, 2, 0)).toBeGreaterThan(4.3);
    expect(mosFromMetrics(20, 2, 0)).toBeLessThanOrEqual(4.5);
  });
  it("drops with loss, jitter and delay", () => {
    const clean = mosFromMetrics(30, 5, 0);
    expect(mosFromMetrics(30, 5, 5)).toBeLessThan(clean);
    expect(mosFromMetrics(30, 80, 0)).toBeLessThan(clean);
    expect(mosFromMetrics(600, 5, 0)).toBeLessThan(clean);
  });
  it("stays within 1..4.5 for extreme input", () => {
    expect(mosFromMetrics(5000, 1000, 100)).toBe(1);
    expect(mosFromMetrics(-5, -5, -5)).toBeLessThanOrEqual(4.5);
    expect(mosFromMetrics(NaN, NaN, NaN)).toBeGreaterThan(4);
  });
  it("bands", () => {
    expect(mosBand(4.3)).toBe("good");
    expect(mosBand(3.6)).toBe("fair");
    expect(mosBand(2.5)).toBe("poor");
  });
});

describe("QualityTracker", () => {
  it("has no summary without packets", () => {
    const q = new QualityTracker();
    expect(q.summary()).toBeNull();
    q.push({ packetsReceived: 0, packetsLost: 0, jitterMs: 0, rttMs: 0 });
    expect(q.summary()).toBeNull();
  });
  it("averages rtt and jitter, loss from the last counters", () => {
    const q = new QualityTracker();
    q.push({ packetsReceived: 50, packetsLost: 0, jitterMs: 4, rttMs: 20 });
    q.push({ packetsReceived: 90, packetsLost: 10, jitterMs: 8, rttMs: 40 });
    const s = q.summary()!;
    expect(s.rtt_ms).toBe(30);
    expect(s.jitter_ms).toBe(6);
    expect(s.loss_pct).toBe(10);
    expect(s.mos).toBeLessThan(4);
  });
});
