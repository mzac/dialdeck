// Per-device ring style (localStorage) and the ring override hook for interceptors.
import { useSyncExternalStore } from "react";
import type { Params } from "./i18n";

export type RingMode = "ring" | "vibrate" | "silent" | "flash";
export const RING_MODES: RingMode[] = ["ring", "vibrate", "silent", "flash"];

export type RingStyle = {
  ringMode: RingMode; // #43
  escalate: boolean; // #42: volume ramps 20 % -> 100 % over 6 s
  slideToAnswer: boolean; // #38
  speakCaller: boolean; // #178
  ringHere: boolean; // #51: master switch for this device
  schedule: boolean; // #51: when on, ring only between `from` and `to` (the incoming call still shows)
  from: string; // "HH:MM"
  to: string; // "HH:MM"; an earlier `to` than `from` means overnight
};

export const DEFAULT_STYLE: RingStyle = {
  ringMode: "ring",
  escalate: false,
  slideToAnswer: false,
  speakCaller: false,
  ringHere: true,
  schedule: false,
  from: "08:00",
  to: "18:00",
};

export const ESCALATE_FROM = 0.2;
export const ESCALATE_MS = 6000;

const KEY = "dialdeck.ringstyle";
const listeners = new Set<() => void>();

function sanitize(raw: unknown): RingStyle {
  const o = (raw && typeof raw === "object" ? raw : {}) as Partial<RingStyle>;
  const hm = (v: unknown, d: string) => (typeof v === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(v) ? v : d);
  return {
    ringMode: RING_MODES.includes(o.ringMode as RingMode) ? (o.ringMode as RingMode) : DEFAULT_STYLE.ringMode,
    escalate: o.escalate === true,
    slideToAnswer: o.slideToAnswer === true,
    speakCaller: o.speakCaller === true,
    ringHere: o.ringHere !== false,
    schedule: o.schedule === true,
    from: hm(o.from, DEFAULT_STYLE.from),
    to: hm(o.to, DEFAULT_STYLE.to),
  };
}

function read(): RingStyle {
  try {
    return sanitize(JSON.parse(localStorage.getItem(KEY) || "{}"));
  } catch {
    return { ...DEFAULT_STYLE };
  }
}

let style: RingStyle = read();

export const getRingStyle = (): RingStyle => style;

export function setRingStyle(patch: Partial<RingStyle>) {
  style = sanitize({ ...style, ...patch });
  try {
    localStorage.setItem(KEY, JSON.stringify(style));
  } catch {
    /* ignore */
  }
  listeners.forEach((fn) => fn());
}

export function useRingStyle(): RingStyle {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => style,
  );
}

const minutes = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3));

/** Is this device allowed to ring at `at`? (#51) */
export function ringsAt(s: RingStyle, at: Date = new Date()): boolean {
  if (!s.ringHere) return false;
  if (!s.schedule) return true;
  const now = at.getHours() * 60 + at.getMinutes();
  const a = minutes(s.from);
  const b = minutes(s.to);
  if (a === b) return true;
  return a < b ? now >= a && now < b : now >= a || now < b;
}

/** The mode that applies right now: the chosen one, or "silent" outside the ring hours / when ringing is off here. */
export function effectiveMode(s: RingStyle = style, at: Date = new Date()): RingMode {
  return ringsAt(s, at) ? s.ringMode : "silent";
}

/** Volume multiplier for escalation `elapsed` ms after the ring started (0.2 -> 1 over 6 s). */
export function escalationGain(elapsed: number): number {
  return Math.min(1, ESCALATE_FROM + ((1 - ESCALATE_FROM) * Math.max(0, elapsed)) / ESCALATE_MS);
}

// ---- ring override ----------------------------------------------------------------------------------------------

/** What `setRingOverride`'s function may return for an incoming call. Every field is optional. */
export type RingOverride = {
  /** Vibration pattern in ms, comma separated ("200,100,200,100,600"). Also the flash cadence. */
  pattern?: string;
  /** true: do not ring, vibrate or flash for this call (the call screen still shows). */
  silent?: boolean;
  /** Ringtone id for this call, "builtin:<id>" or "custom:<id>", used instead of the user's choice. */
  ringtone?: string;
};
/** The call fields an override can look at. The engine's `Call` satisfies it. */
export type RingCall = { id: string; remote: string; remoteName?: string; ringPattern?: string; [k: string]: unknown };

let override: ((call: RingCall) => RingOverride | undefined | void) | null = null;

/**
 * Contract (I3 uses it for distinctive ring and intercom): `setRingOverride(fn)` registers ONE function, called when an
 * incoming call starts ringing with the call, returning `{pattern?: string, silent?: boolean, ringtone?: string}` or
 * nothing. Pass `null` to remove it. An exception in `fn` is ignored (normal ringing).
 */
export function setRingOverride(fn: ((call: RingCall) => RingOverride | undefined | void) | null) {
  override = fn;
}

export function ringOverrideFor(call: RingCall | undefined): RingOverride {
  if (!call || !override) return {};
  try {
    return override(call) || {};
  } catch {
    return {};
  }
}

/** Parse "200,100,200" into vibrate() milliseconds. Returns undefined when it is not a sensible pattern. */
export function parsePattern(p: string | undefined): number[] | undefined {
  if (!p) return undefined;
  const parts = p.split(/[\s,]+/).filter(Boolean).map(Number);
  if (!parts.length || parts.length > 20 || parts.some((n) => !Number.isFinite(n) || n < 0 || n > 3000)) return undefined;
  return parts;
}

/** `useT()` result for keys in `i18n/en/incoming.json`: `const t = useT() as LooseT` (MessageKey is not widened yet). */
export type LooseT = (key: string, params?: Params) => string;

// ---- last call with this caller (#44)

export type HistoryRow = { remote_number: string; started_at: number; seconds: number; disposition: string | null };

const tail = (n: string) => n.replace(/\D/g, "").slice(-9);

/** The most recent finished call with this number (newest first, as /api/history returns it). */
export function pickLastCall(rows: HistoryRow[], remote: string): HistoryRow | undefined {
  const want = tail(remote);
  if (!want) return undefined;
  return rows.find((r) => r.disposition !== null && tail(r.remote_number) === want);
}
