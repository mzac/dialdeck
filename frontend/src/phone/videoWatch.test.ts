import { describe, expect, it } from "vitest";
import { MAX_RESTARTS, newWatch, RESTART_COOLDOWN_MS, stepWatch } from "./videoWatch";

/** Drive the watch one second at a time; `video(t)` / `audio(t)` give the counters. */
function run(secs: number, video: (t: number) => number, audio = (t: number) => t * 100, expected = true) {
  const s = newWatch(0);
  const acts: [number, string][] = [];
  for (let t = 1; t <= secs; t++) {
    const a = stepWatch(s, { now: t * 1000, videoBytes: video(t), audioBytes: audio(t), expected });
    if (a) acts.push([t, a]);
  }
  return { s, acts };
}

describe("stepWatch", () => {
  it("does nothing while video keeps growing", () => {
    expect(run(60, (t) => t * 1000).acts).toEqual([]);
  });
  it("asks for a keyframe after 4 s flat, then restarts 4 s later", () => {
    const { acts } = run(15, (t) => (t < 5 ? t * 1000 : 4000));
    expect(acts).toEqual([
      [8, "keyframe"],
      [12, "restart"],
    ]);
  });
  it("a keyframe that works ends the episode", () => {
    const { acts, s } = run(30, (t) => (t < 5 ? t * 1000 : t < 9 ? 4000 : t * 1000));
    expect(acts).toEqual([[8, "keyframe"]]);
    expect(s.keyframeAt).toBe(0);
  });
  it("never acts when audio is not flowing either", () => {
    expect(run(60, () => 5000, () => 100).acts).toEqual([]);
  });
  it("never acts when video is not expected (held, audio only)", () => {
    expect(run(60, () => 0, undefined, false).acts).toEqual([]);
  });
  it("rate-limits restarts per call and spaces them", () => {
    const { acts } = run(300, () => 4000);
    const restarts = acts.filter((a) => a[1] === "restart").map((a) => a[0]);
    expect(restarts.length).toBe(MAX_RESTARTS);
    expect(restarts[1]! - restarts[0]!).toBeGreaterThanOrEqual(RESTART_COOLDOWN_MS / 1000);
  });
});
