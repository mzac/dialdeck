// Intercom / Page buttons (I4): the button store plus the press-and-hold "walkie-talkie" controller.
// Press dials the target on the button's line, the mic is live only while held, release mutes and hangs up after a
// short per-device delay unless the button is pressed again (the same call is then unmuted).
import { create } from "zustand";
import { api } from "../api";
import { phone, usePhone, type Call } from "../phone/engine";
import { haptic } from "./haptics";
import { toast } from "./toast";
import { t } from "./i18n";
import { usePtt } from "./pushToTalk";
import { passDialGate } from "./dialer";
import { isEmergency, myEmergencyNumbers } from "./policy";

export type PageButton = { id: number; label: string; target: string; profile_id: number | null; shared: boolean };
type Listing = { buttons: PageButton[]; shared: PageButton[] };
export const MAX_PER_LINE = 8;

type Store = {
  buttons: PageButton[];
  shared: PageButton[];
  loaded: boolean;
  load: (force?: boolean) => Promise<void>;
  add: (profileId: number, label: string, target: string) => Promise<void>;
  edit: (id: number, label: string, target: string) => Promise<void>;
  remove: (id: number) => Promise<void>;
  addHousehold: (label: string, target: string) => Promise<void>;
  editHousehold: (id: number, label: string, target: string) => Promise<void>;
  removeHousehold: (id: number) => Promise<void>;
};

let inflight: Promise<void> | null = null;

export const usePaging = create<Store>((set, get) => {
  const reload = () => get().load(true);
  return {
    buttons: [],
    shared: [],
    loaded: false,
    load: async (force = false) => {
      if (get().loaded && !force) return;
      inflight ??= api
        .get<Listing>("/api/paging")
        .then((r) => set({ buttons: r.buttons, shared: r.shared, loaded: true }))
        .finally(() => {
          inflight = null;
        });
      await inflight;
    },
    add: async (profile_id, label, target) => {
      await api.post("/api/paging", { profile_id, label, target });
      await reload();
    },
    edit: async (id, label, target) => {
      await api.put(`/api/paging/${id}`, { label, target });
      await reload();
    },
    remove: async (id) => {
      await api.del(`/api/paging/${id}`);
      await reload();
    },
    addHousehold: async (label, target) => {
      await api.post("/api/paging/household", { label, target });
      await reload();
    },
    editHousehold: async (id, label, target) => {
      await api.put(`/api/paging/household/${id}`, { label, target });
      await reload();
    },
    removeHousehold: async (id) => {
      await api.del(`/api/paging/household/${id}`);
      await reload();
    },
  };
});

/** The buttons shown for one line: its own plus the household buttons. Household ones come last. */
export function buttonsFor(s: { buttons: PageButton[]; shared: PageButton[] }, profileId: number | null): PageButton[] {
  if (profileId === null) return [];
  return [...s.buttons.filter((b) => b.profile_id === profileId), ...s.shared];
}

// ---- per-device hang-up delay ----
const DELAY_KEY = "dialdeck.paging.delay";
export const DEFAULT_DELAY_MS = 1500;
export function getDelayMs(): number {
  try {
    const v = Number(localStorage.getItem(DELAY_KEY));
    return Number.isFinite(v) && v >= 0 && localStorage.getItem(DELAY_KEY) !== null ? Math.min(v, 30000) : DEFAULT_DELAY_MS;
  } catch {
    return DEFAULT_DELAY_MS;
  }
}
export function setDelayMs(ms: number) {
  try {
    localStorage.setItem(DELAY_KEY, String(Math.max(0, Math.min(30000, Math.round(ms)))));
  } catch {
    /* ignore */
  }
}

// ---- the controller ----
export type PageSession = { key: string; profileId: number; target: string; callId: string | null; holding: boolean };
export const usePageSession = create<{ s: PageSession | null }>(() => ({ s: null }));
export type PagePhase = "idle" | "connecting" | "talking" | "closing";

export const keyOf = (profileId: number, b: PageButton) => `${profileId}:${b.shared ? "h" : "u"}${b.id}`;

let closeTimer = 0;
const clearClose = () => {
  clearTimeout(closeTimer);
  closeTimer = 0;
};
const patch = (p: Partial<PageSession>) => usePageSession.setState((st) => (st.s ? { s: { ...st.s, ...p } } : st));
const end = () => {
  clearClose();
  usePageSession.setState({ s: null });
};

function callOf(s: PageSession): Call | undefined {
  const calls = usePhone.getState().calls;
  return s.callId ? calls.find((c) => c.id === s.callId) : undefined;
}

/** The phase of one button's session, for rendering. */
export function phaseOf(s: PageSession | null, call: Call | undefined, key: string): PagePhase {
  if (!s || s.key !== key) return "idle";
  if (!s.holding) return "closing";
  return call?.state === "active" ? "talking" : "connecting";
}

function audioSenders() {
  return (phone.getPeerConnection()?.getSenders() ?? []).filter((x) => x.track?.kind === "audio");
}

/** Make the call's mic match the button: live only while held (or while Space push-to-talk is down). */
function reconcile() {
  const s = usePageSession.getState().s;
  if (!s) return;
  const call = callOf(s);
  if (!call || call.state === "ended") return;
  if (call.muted === s.holding && usePhone.getState().call?.id === call.id) phone.toggleMute(); // held -> unmuted
  const live = s.holding || usePtt.getState().talking;
  audioSenders().forEach((x) => (x.track!.enabled = live && !call.held));
}

function startCloseTimer() {
  clearClose();
  closeTimer = window.setTimeout(() => {
    const s = usePageSession.getState().s;
    if (!s || s.holding || usePtt.getState().talking) return;
    const call = callOf(s);
    if (call && call.state !== "ended") phone.hangup(call.id);
    end();
  }, getDelayMs());
}

// Follow the engine: adopt our outgoing call, keep the mic in step, and clear the session when the call is gone.
usePhone.subscribe(() => {
  const s = usePageSession.getState().s;
  if (!s) return;
  if (!s.callId) {
    // No other call can be up while a page starts, so the one outgoing call on this line is ours, even when a dial
    // interceptor rewrote the number (the remote then no longer equals the target).
    const c = usePhone.getState().calls.find((x) => x.direction === "out" && x.profileId === s.profileId && x.state !== "ended");
    if (c) {
      patch({ callId: c.id });
      reconcile();
      if (!s.holding) startCloseTimer(); // released before the call object existed
    }
    return;
  }
  const call = callOf(s);
  if (!call || call.state === "ended") {
    end();
    return;
  }
  reconcile();
});
// Space push-to-talk while the call is closing keeps it open, and restarts the delay afterwards.
usePtt.subscribe((p, prev) => {
  const s = usePageSession.getState().s;
  if (!s || s.holding || p.talking === prev.talking) return;
  if (p.talking) clearClose();
  else startCloseTimer();
});

let pressing = false; // the button is physically down (it may be released while the dial gate is still open)

export async function pagePress(profileId: number, b: PageButton): Promise<void> {
  const key = keyOf(profileId, b);
  clearClose();
  haptic("tap");
  pressing = true;
  const cur = usePageSession.getState().s;
  if (cur && cur.key === key && cur.callId && callOf(cur)) {
    patch({ holding: true }); // pressed again within the delay: the same call, mic back on
    reconcile();
    return;
  }
  if (usePhone.getState().calls.some((c) => c.state !== "ended") || cur) {
    toast(t("paging.busy"), { tone: "warn" });
    return;
  }
  // A page is never an emergency call (the server refuses such buttons too); everything else passes the same gate as the
  // call button (microphone primer on the very first call).
  if (isEmergency(b.target, await myEmergencyNumbers())) {
    pressing = false;
    toast(t("paging.emergency"), { tone: "warn" });
    return;
  }
  if (!(await passDialGate(b.target)) || usePageSession.getState().s || usePhone.getState().calls.some((c) => c.state !== "ended")) {
    pressing = false;
    return;
  }
  usePageSession.setState({ s: { key, profileId, target: b.target, callId: null, holding: pressing } });
  await phone.dial(b.target, profileId);
  const s = usePageSession.getState().s;
  if (s?.key === key && !s.callId) {
    // no call appeared: blocked by policy, not registered, or refused
    end();
    return;
  }
  if (s?.key === key && !s.holding) startCloseTimer(); // released before the invite went out
}

export function pageRelease(): void {
  pressing = false;
  const s = usePageSession.getState().s;
  if (!s || !s.holding) return;
  haptic("success");
  patch({ holding: false });
  reconcile();
  if (s.callId) startCloseTimer();
}

/** Hang up now (Escape, unmount safety). */
export function pageAbort() {
  const s = usePageSession.getState().s;
  const call = s ? callOf(s) : undefined;
  if (call) phone.hangup(call.id);
  end();
}
