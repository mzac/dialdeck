/** Self-recovery for a video stream that stops entirely (issue #83): pure decision logic, no browser APIs.
 *
 * Fed one sample per second (inbound video/audio byte counters). When video bytes stop growing for a while although
 * audio still flows, it asks first for a keyframe, then, if the stream stays dead, for a renegotiation. Rate-limited. */

export const KEYFRAME_AFTER_MS = 4000; // video bytes flat this long (audio still flowing) → request a keyframe
export const RESTART_AFTER_MS = 8000; // still flat this long after the keyframe request → renegotiate (ICE restart)
export const RESTART_COOLDOWN_MS = 30000; // minimum gap between two restarts
export const MAX_RESTARTS = 2; // per call; a stream that keeps dying is not something to keep poking at
const AUDIO_FRESH_MS = 3000; // audio counts as "flowing" when it grew within this window

export type WatchAction = "keyframe" | "restart" | null;

export interface WatchState {
  videoBytes: number;
  audioBytes: number;
  videoGrewAt: number; // last time video bytes grew (or the watch re-armed)
  audioGrewAt: number;
  keyframeAt: number; // 0 = no keyframe request outstanding
  restartAt: number; // last restart, -Infinity = never
  keyframes: number; // attempts so far (per call)
  restarts: number;
}

export interface WatchSample {
  now: number;
  videoBytes: number;
  audioBytes: number;
  expected: boolean; // call active, not held, remote video negotiated
}

export const newWatch = (now = 0): WatchState => ({
  videoBytes: 0,
  audioBytes: 0,
  videoGrewAt: now,
  audioGrewAt: now,
  keyframeAt: 0,
  restartAt: -Infinity,
  keyframes: 0,
  restarts: 0,
});

/** Advance the state with one sample; returns the action to take now (mutates `s`). */
export function stepWatch(s: WatchState, x: WatchSample): WatchAction {
  if (!x.expected) {
    // not expecting video (held, audio-only, upgrade pending): re-arm so the clock starts when it is expected
    s.videoGrewAt = s.audioGrewAt = x.now;
    s.videoBytes = x.videoBytes;
    s.audioBytes = x.audioBytes;
    s.keyframeAt = 0;
    return null;
  }
  if (x.audioBytes > s.audioBytes) s.audioGrewAt = x.now;
  s.audioBytes = x.audioBytes;
  if (x.videoBytes > s.videoBytes) {
    s.videoGrewAt = x.now;
    s.keyframeAt = 0; // recovered (or never stalled)
  }
  s.videoBytes = x.videoBytes;
  if (x.now - s.videoGrewAt < KEYFRAME_AFTER_MS) return null;
  if (x.now - s.audioGrewAt > AUDIO_FRESH_MS) return null; // audio stopped too: the network, not the video stream
  if (!s.keyframeAt) {
    s.keyframeAt = x.now;
    s.keyframes++;
    return "keyframe";
  }
  if (x.now - s.keyframeAt >= RESTART_AFTER_MS - KEYFRAME_AFTER_MS && s.restarts < MAX_RESTARTS && x.now - s.restartAt >= RESTART_COOLDOWN_MS) {
    s.restartAt = x.now;
    s.restarts++;
    s.keyframeAt = 0;
    s.videoGrewAt = x.now; // give the renegotiated stream a fresh window before the next keyframe request
    return "restart";
  }
  return null;
}
