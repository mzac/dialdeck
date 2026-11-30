import { describe, expect, it } from "vitest";
import { MAX_RESTARTS, newWatch, RESTART_COOLDOWN_MS, stepWatch } from "./videoWatch";

/** Drive the watch one second at a time; `video(t)` / `audio(t)` give the counters. */
function run(secs: number, video: (t: number) => number, audio = (t: number) => t * 100, expected = true, restart = true) {
  const s = newWatch(0);
  const acts: [number, string][] = [];
  for (let t = 1; t <= secs; t++) {
    const a = stepWatch(s, { now: t * 1000, videoBytes: video(t), audioBytes: audio(t), expected, restart });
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
    // video flows 3 s out of every 40 s, then dies: each episode may restart once, at most MAX_RESTARTS in all
    const { acts } = run(400, (t) => (Math.floor(t / 40) * 3 + Math.min(t % 40, 3)) * 1000);
    const restarts = acts.filter((a) => a[1] === "restart").map((a) => a[0]);
    expect(restarts.length).toBe(MAX_RESTARTS);
    expect(restarts[1]! - restarts[0]!).toBeGreaterThanOrEqual(RESTART_COOLDOWN_MS / 1000);
  });
  it("keyframe requests only (no restart) unless restarts are enabled", () => {
    const { acts, s } = run(120, (t) => (t < 5 ? t * 1000 : 4000), undefined, true, false);
    expect(acts).toEqual([[8, "keyframe"]]);
    expect(s.restarts).toBe(0);
  });
  it("never flowed (far end sends no video) → no action, ever", () => {
    expect(run(120, () => 0).acts).toEqual([]);
  });
  it("one keyframe and one restart per dead episode, then silence until bytes flow again", () => {
    const { acts } = run(200, (t) => (t < 5 ? t * 1000 : 4000));
    expect(acts).toEqual([
      [8, "keyframe"],
      [12, "restart"],
    ]);
  });
  it("a sample gap (hold, focus switch) re-baselines instead of firing on stale timers", () => {
    const s = newWatch(0);
    for (let t = 1; t <= 5; t++) stepWatch(s, { now: t * 1000, videoBytes: t * 1000, audioBytes: t * 100, expected: true });
    // 60 s unwatched, video now flat but audio growing
    const a = stepWatch(s, { now: 65000, videoBytes: 5000, audioBytes: 9000, expected: true });
    expect(a).toBeNull();
    expect(s.armed).toBe(false);
    expect(stepWatch(s, { now: 66000, videoBytes: 5000, audioBytes: 9100, expected: true })).toBeNull();
  });
});
