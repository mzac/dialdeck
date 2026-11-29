// Network-resilience helpers for the phone engine: what changed (network / tab lifecycle) and
// whether the media path is weak. Pure browser APIs, no SIP here.

export type NetTrigger = "offline" | "online" | "connection";
export type LifeTrigger = "resume" | "gap" | "visible";

type NavConnection = EventTarget & { type?: string; effectiveType?: string };

/** online / offline / navigator.connection `change` (Wi-Fi to cellular handover). Returns an unsubscribe. */
export function watchNetwork(cb: (t: NetTrigger) => void): () => void {
  const on = () => cb("online");
  const off = () => cb("offline");
  window.addEventListener("online", on);
  window.addEventListener("offline", off);
  const conn = (navigator as Navigator & { connection?: NavConnection }).connection;
  const change = () => cb("connection");
  conn?.addEventListener("change", change);
  return () => {
    window.removeEventListener("online", on);
    window.removeEventListener("offline", off);
    conn?.removeEventListener("change", change);
  };
}

export const HEARTBEAT_MS = 5000;
export const GAP_MS = 20000;

/**
 * Tab lifecycle: Page Lifecycle `resume`, `pageshow` (bfcache), and a 5 s heartbeat that notices a >20 s gap
 * (timers don't run in a frozen tab, so a gap means we slept). `visible` is a plain tab-visible event.
 */
export function watchLifecycle(cb: (t: LifeTrigger) => void, now: () => number = Date.now): () => void {
  let last = now();
  const beat = () => {
    const t = now();
    const gap = t - last;
    last = t;
    if (gap > GAP_MS) cb("gap");
  };
  const timer = window.setInterval(beat, HEARTBEAT_MS);
  const resume = () => {
    last = now();
    cb("resume");
  };
  const pageshow = (e: Event) => {
    if ((e as PageTransitionEvent).persisted) resume();
  };
  const vis = () => {
    if (document.visibilityState !== "visible") return;
    beat(); // detects a long sleep before any timer had a chance to
    cb("visible");
  };
  document.addEventListener("resume", resume);
  window.addEventListener("pageshow", pageshow);
  document.addEventListener("visibilitychange", vis);
  return () => {
    clearInterval(timer);
    document.removeEventListener("resume", resume);
    window.removeEventListener("pageshow", pageshow);
    document.removeEventListener("visibilitychange", vis);
  };
}

export type NetSample = { t: number; packetsReceived: number; packetsLost: number; jitterMs: number; rttMs: number };

export const WEAK = { windowMs: 6000, lossPct: 5, jitterMs: 50, rttMs: 400, clearMs: 6000 };

/**
 * Rolling 6 s of media stats. `push` returns true while the connection is weak: loss > 5 %, jitter > 50 ms or
 * RTT > 400 ms over the window; it clears once 6 s have passed without any of those.
 * Example: 10 of 100 packets lost in the window -> weak; 6 s of clean samples later -> not weak.
 */
export class WeakNetMonitor {
  private samples: NetSample[] = [];
  private lastBad = -Infinity;

  push(s: NetSample): boolean {
    this.samples.push(s);
    while (this.samples.length > 1 && s.t - this.samples[0]!.t > WEAK.windowMs) this.samples.shift();
    const first = this.samples[0]!;
    const recv = s.packetsReceived - first.packetsReceived;
    const lost = s.packetsLost - first.packetsLost;
    const loss = recv + lost > 0 ? (Math.max(lost, 0) / (recv + lost)) * 100 : 0;
    const avg = (f: (x: NetSample) => number) => this.samples.reduce((a, x) => a + f(x), 0) / this.samples.length;
    if (loss > WEAK.lossPct || avg((x) => x.jitterMs) > WEAK.jitterMs || avg((x) => x.rttMs) > WEAK.rttMs) this.lastBad = s.t;
    return s.t - this.lastBad < WEAK.clearMs;
  }

  reset() {
    this.samples = [];
    this.lastBad = -Infinity;
  }
}

export const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Resolve with `p`, or reject after `ms`. */
export function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("timeout")), ms);
    p.then(
      (v) => {
        clearTimeout(t);
        resolve(v);
      },
      (e) => {
        clearTimeout(t);
        reject(e);
      },
    );
  });
}

/** Should a refused INVITE be dialled again after refreshing the line's web credential? Only for an authentication refusal
 * that came before any provisional response, and only once. */
export function wantsCredRetry(code: number, sawProgress: boolean, alreadyRetried?: boolean): boolean {
  return (code === 401 || code === 403 || code === 407) && !sawProgress && !alreadyRetried;
}
