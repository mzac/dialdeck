// In-call tools that outlive the call screen: stats sampling for the quality score (#120), hold reminder (#63),
// minute chimes (#68), and handing the finished call to the post-call sheet (#72) or saving its note (#66).
import { create } from "zustand";
import { api } from "../api";
import { holdBeep, markChime } from "../phone/tones";
import { type Call, phone, usePhone } from "../phone/engine";
import { clearNote, getInCallPrefs, getNote, POST_CALL_MIN_S } from "./incallPrefs";
import { type QualitySummary, QualityTracker } from "./quality";

export const HOLD_BEEP_MS = 30000;
const TICK_MS = 2000;

export type FinishedCall = {
  profileId: number;
  direction: "in" | "out";
  number: string;
  name: string;
  startedAtMs: number; // when this browser first saw the call (the server matches its row within +-15 s)
  durationS: number;
  quality: QualitySummary | null;
  note: string;
};

type Session = { first: number; q: QualityTracker; chimed: Set<number> };
const sessions = new Map<string, Session>();

/** The call the post-call sheet should show, or null. Cleared by the sheet. */
export const usePostCall = create<{ pending: FinishedCall | null; set: (c: FinishedCall | null) => void }>((set) => ({
  pending: null,
  set: (pending) => set({ pending }),
}));

export type AnnotateBody = {
  profile_id: number;
  direction: "in" | "out";
  number: string;
  started_at_ms: number;
  note?: string;
  rating?: number;
  quality?: QualitySummary;
};

type Extra = { note?: string; rating?: number | null };

/** J3 contract: POST /api/history/annotate -> {id}. */
export function annotate(c: FinishedCall, extra: Extra): Promise<{ id: number }> {
  const body: AnnotateBody = { profile_id: c.profileId, direction: c.direction, number: c.number, started_at_ms: c.startedAtMs };
  const note = (extra.note ?? c.note).trim();
  if (note) body.note = note.slice(0, 1000);
  if (extra.rating) body.rating = extra.rating;
  if (c.quality) body.quality = c.quality;
  return api.post<{ id: number }>("/api/history/annotate", body);
}

export const hasSomethingToSave = (c: FinishedCall, extra: Extra = {}) => !!((extra.note ?? c.note).trim() || extra.rating || c.quality);

function onEnded(call: Call, durationS: number) {
  const s = sessions.get(call.id);
  sessions.delete(call.id);
  const note = getNote(call.id);
  clearNote(call.id);
  if (call.startedAt === null || !s) return; // never answered: nothing to annotate
  const fin: FinishedCall = {
    profileId: call.profileId,
    direction: call.direction,
    number: call.remote,
    name: call.remoteName,
    startedAtMs: s.first,
    durationS,
    quality: s.q.summary(),
    note,
  };
  if (getInCallPrefs().postCall === "long" && durationS >= POST_CALL_MIN_S) usePostCall.getState().set(fin);
  else if (hasSomethingToSave(fin)) void annotate(fin, {}).catch(() => {}); // best effort: a note or the score still lands in history
}

let heldBeepAt = 0;
let installed = false;

async function tick() {
  const now = Date.now();
  const prefs = getInCallPrefs();
  const calls = usePhone.getState().calls.filter((c) => c.state !== "ended" && c.state !== "incoming");
  if (prefs.holdBeep && calls.some((c) => c.held)) {
    if (now - heldBeepAt >= HOLD_BEEP_MS) {
      holdBeep();
      heldBeepAt = now;
    }
  } else heldBeepAt = now; // the first beep comes 30 s after a call is put on hold
  for (const c of calls) {
    if (c.state !== "active" || c.startedAt === null) continue;
    const s = sessions.get(c.id);
    if (!s) continue;
    const mins = (now - c.startedAt) / 60000;
    for (const m of prefs.chimes) {
      if (mins >= m && !s.chimed.has(m)) {
        s.chimed.add(m);
        if (mins < m + 1) markChime(); // not for marks long past (the tab slept)
      }
    }
    if (!c.held && !c.reconnecting) {
      const st = await phone.stats(c.id).catch(() => null);
      if (st) s.q.push(st);
    }
  }
}

/** Idempotent; called by InCall. */
export function installInCallTools() {
  if (installed) return;
  installed = true;
  const seen = (calls: Call[]) => {
    for (const c of calls) if (c.state !== "ended" && !sessions.has(c.id)) sessions.set(c.id, { first: Date.now(), q: new QualityTracker(), chimed: new Set() });
  };
  seen(usePhone.getState().calls);
  usePhone.subscribe((st) => seen(st.calls));
  phone.events.on("ended", (call, sum) => onEnded(call, sum.durationS));
  window.setInterval(() => void tick(), TICK_MS);
}
