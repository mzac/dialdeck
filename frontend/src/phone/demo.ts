// Demo mode (#161): a simulated phone for trying DialDeck without an account. Plugs into the engine's `setSimulator` hook, so
// dial/answer/decline/hangup/sendDtmf come here instead of SIP. Nothing here creates a SIP session, a WebSocket message or a
// history row: calls live only in the `usePhone` store (via setSimulatedCalls) and vanish when demo mode ends.
import { create } from "zustand";
import { useApp } from "../store";
import { type Call, phone, type Simulator, setSimulatedCalls, usePhone } from "./engine";
import { connectTone, disconnectTone, startRingback, startRingtone, stopTones } from "./tones";

export const DEMO_CALLER = "Demo caller";
const INCOMING_AFTER_MS = 5000;
const RING_MS = 2500; // fake ringback before an outgoing demo call is "answered"

export const useDemo = create<{ active: boolean }>(() => ({ active: false }));
export const demoActive = () => useDemo.getState().active;

let timers: ReturnType<typeof setTimeout>[] = [];
let saved: { reg: ReturnType<typeof usePhone.getState>["reg"]; regError: string } | null = null;
let seq = 0;
let unsub: (() => void) | null = null;

const later = (fn: () => void, ms: number) => {
  timers.push(setTimeout(fn, ms));
};
const calls = () => usePhone.getState().calls;
const publish = (next: Call[], focus: string | null = usePhone.getState().call?.id ?? null) => setSimulatedCalls(next, focus);
const patch = (id: string, c: Partial<Call>) => publish(calls().map((x) => (x.id === id ? { ...x, ...c } : x)));
const mk = (direction: "in" | "out", remote: string, remoteName: string, state: Call["state"]): Call => ({
  id: `demo-${++seq}`,
  direction,
  remote,
  remoteName,
  state,
  startedAt: null,
  muted: false,
  held: false,
  profileId: useApp.getState().profiles[0]?.id ?? 0,
  line: "Demo",
});

function endCall(id: string, reason?: string) {
  const c = calls().find((x) => x.id === id);
  if (!c || c.state === "ended") return;
  stopTones();
  disconnectTone();
  // Same shape as a real ended call: the screen shows "Call ended" until dismissed. No history row is written.
  patch(id, { state: "ended", endReason: reason });
  // The other live call (if any) takes over the screen; it stays held, so the screen offers Resume.
  const other = calls().find((x) => x.id !== id && x.state !== "ended");
  if (other && usePhone.getState().call?.id === id) publish(calls(), other.id);
}

const live = () => calls().filter((c) => c.state !== "ended");
/** Put every other established call on hold (at most one live, un-held call, like the real engine). */
const holdOthers = (id: string) => {
  const next = calls().map((x) => (x.id !== id && x.state === "active" ? { ...x, held: true } : x));
  publish(next);
};

const sim: Simulator = {
  dial(number) {
    const open = live();
    // A second call only comes from "Add call": exactly one established call, already on hold.
    if (open.length > 1 || (open.length === 1 && !(open[0]!.state === "active" && open[0]!.held))) return;
    const c = mk("out", number, "", "dialing");
    publish([...open, c], c.id);
    later(() => {
      patch(c.id, { state: "ringing" });
      startRingback();
    }, 300);
    later(() => {
      if (calls().find((x) => x.id === c.id)?.state !== "ringing") return;
      stopTones();
      connectTone();
      patch(c.id, { state: "active", startedAt: Date.now() });
    }, 300 + RING_MS);
  },
  answer(id) {
    const c = calls().find((x) => x.id === id) ?? usePhone.getState().call;
    if (!c || c.state !== "incoming") return;
    stopTones();
    connectTone();
    holdOthers(c.id); // call waiting: the current call goes on hold
    publish(
      calls().map((x) => (x.id === c.id ? { ...x, state: "active" as const, startedAt: Date.now() } : x)),
      c.id,
    );
  },
  decline(id) {
    endCall(id, "Declined");
  },
  hangup(id) {
    const c = calls().find((x) => x.id === id) ?? usePhone.getState().call;
    if (c) endCall(c.id);
  },
  toggleHold(id) {
    const c = calls().find((x) => x.id === id) ?? usePhone.getState().call;
    if (!c || c.state !== "active") return false;
    if (c.held) {
      holdOthers(c.id); // resuming holds the other call first
      publish(calls().map((x) => (x.id === c.id ? { ...x, held: false } : x)), c.id);
    } else patch(c.id, { held: true });
    return true;
  },
  ensureHeld(id) {
    const c = calls().find((x) => x.id === id) ?? usePhone.getState().call;
    if (!c || c.state !== "active") return false;
    if (!c.held) patch(c.id, { held: true });
    return true;
  },
  swap() {
    const act = live().filter((c) => c.state === "active");
    if (act.length < 2) return;
    const target = act.find((c) => c.held) ?? act[0]!;
    holdOthers(target.id);
    publish(calls().map((x) => (x.id === target.id ? { ...x, held: false } : x)), target.id);
  },
  endAndAnswer(id) {
    for (const c of live()) if (c.id !== id && c.state !== "incoming") endCall(c.id);
    sim.answer?.(id);
  },
  sendDtmf(digits) {
    const c = usePhone.getState().call;
    if (c?.state === "active") patch(c.id, { dtmfSent: (c.dtmfSent ?? "") + digits });
  },
};

function ringDemoCaller() {
  if (!demoActive() || calls().some((c) => c.state !== "ended")) return;
  const c = mk("in", "100", DEMO_CALLER, "incoming");
  publish([...calls(), c], c.id);
  startRingtone(c.remote);
}

export function startDemo() {
  if (demoActive()) return;
  const s = usePhone.getState();
  saved = { reg: s.reg, regError: s.regError };
  useDemo.setState({ active: true });
  phone.setSimulator(sim);
  usePhone.setState({ reg: "registered", regError: "" }); // lets the dialer's call button work without an account
  useApp.getState().setPage("phone");
  later(ringDemoCaller, INCOMING_AFTER_MS);
  // Adding a real account ends the demo at once, so real dials never reach the simulator and the engine owns `reg` again.
  unsub = useApp.subscribe((st, prev) => {
    if (st.profiles.length > 0 && prev.profiles.length === 0) exitDemo();
  });
}

export function exitDemo() {
  if (!demoActive()) return;
  timers.forEach(clearTimeout);
  timers = [];
  stopTones();
  phone.setSimulator(null);
  useDemo.setState({ active: false });
  publish(
    calls().filter((c) => !c.id.startsWith("demo-")),
    null,
  );
  unsub?.();
  unsub = null;
  // Put back the pre-demo registration state only if it is still our fake one and no real account exists now.
  const now = usePhone.getState();
  if (saved && useApp.getState().profiles.length === 0 && now.reg === "registered" && now.regError === "") usePhone.setState(saved);
  saved = null;
}
