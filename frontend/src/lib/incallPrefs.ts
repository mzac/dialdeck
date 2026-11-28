// In-call tool settings (this device, localStorage): hold reminder beep, minute chimes, hang-up guard, post-call sheet.
import { useSyncExternalStore } from "react";

export type PostCallMode = "off" | "long"; // long = after calls over 10 s
export type InCallPrefs = {
  holdBeep: boolean; // #63: a soft beep every 30 s while a call is held
  chimes: number[]; // #68: minute marks, e.g. [10, 30]
  guard: boolean; // #73: confirm hang-up
  guardMin: number; // ... when the call is at least this many minutes long (0 = always) or a call is on hold
  postCall: PostCallMode; // #72
};

export const DEFAULT_PREFS: InCallPrefs = { holdBeep: true, chimes: [], guard: false, guardMin: 10, postCall: "off" };
export const POST_CALL_MIN_S = 10;
export const MAX_CHIMES = 6;
const KEY = "dialdeck.incall";
const listeners = new Set<() => void>();

export function sanitize(raw: unknown): InCallPrefs {
  const o = (raw && typeof raw === "object" ? raw : {}) as Partial<InCallPrefs>;
  const marks = Array.isArray(o.chimes) ? o.chimes : [];
  const chimes = [...new Set(marks.map(Number).filter((n) => Number.isInteger(n) && n >= 1 && n <= 600))].sort((a, b) => a - b).slice(0, MAX_CHIMES);
  const gm = Number(o.guardMin);
  return {
    holdBeep: o.holdBeep !== false,
    chimes,
    guard: o.guard === true,
    guardMin: Number.isFinite(gm) && gm >= 0 && gm <= 600 ? Math.round(gm) : DEFAULT_PREFS.guardMin,
    postCall: o.postCall === "long" ? "long" : "off",
  };
}

/** "10, 30 min" typed by the user to a sorted list of marks (junk ignored). */
export function parseMarks(text: string): number[] {
  return sanitize({ chimes: text.split(/[^\d]+/).filter(Boolean) }).chimes;
}

function read(): InCallPrefs {
  try {
    return sanitize(JSON.parse(localStorage.getItem(KEY) || "{}"));
  } catch {
    return { ...DEFAULT_PREFS };
  }
}
let cache = read();

export const getInCallPrefs = () => cache;
export function setInCallPrefs(patch: Partial<InCallPrefs>) {
  cache = sanitize({ ...cache, ...patch });
  try {
    localStorage.setItem(KEY, JSON.stringify(cache));
  } catch {
    /* ignore */
  }
  listeners.forEach((fn) => fn());
}
export function useInCallPrefs(): InCallPrefs {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => cache,
  );
}

/** Whether Hang up should ask first: a call is on hold, or this call has run for at least `guardMin` minutes. */
export function needsHangupConfirm(p: InCallPrefs, elapsedS: number, anyHeld: boolean): boolean {
  return p.guard && (anyHeld || elapsedS >= p.guardMin * 60);
}

// ---- #66 call notes: a draft per call, kept for the page session --------------------------------------------

const notes = new Map<string, string>();
const NOTE_KEY = (id: string) => `dialdeck.callnote.${id}`;
export function getNote(callId: string): string {
  const hit = notes.get(callId);
  if (hit !== undefined) return hit;
  try {
    return sessionStorage.getItem(NOTE_KEY(callId)) ?? "";
  } catch {
    return "";
  }
}
export function setNote(callId: string, text: string) {
  notes.set(callId, text);
  try {
    if (text) sessionStorage.setItem(NOTE_KEY(callId), text);
    else sessionStorage.removeItem(NOTE_KEY(callId));
  } catch {
    /* ignore */
  }
}
/** Sign-out: drop every in-memory draft (the sessionStorage copies are wiped by lib/storage.ts). */
export function resetNotes() {
  notes.clear();
}
export function clearNote(callId: string) {
  notes.delete(callId);
  try {
    sessionStorage.removeItem(NOTE_KEY(callId));
  } catch {
    /* ignore */
  }
}
