// One active DialDeck tab per browser (Web Locks). Two tabs registering the same phone would both ring and fight over
// the microphone. Browsers without Web Locks simply skip this and behave as before.
import { create } from "zustand";

const NAME = "dialdeck-phone";
const supported = typeof navigator !== "undefined" && !!navigator.locks?.request;
const bc = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel(NAME) : null;

/** pending: still asking · active: this tab owns the phone · other: another tab does (otherInCall: and it is on a call) */
export const useTab = create<{ state: "pending" | "active" | "other"; otherInCall: boolean }>(() => ({
  state: supported ? "pending" : "active",
  otherInCall: false,
}));

let release: (() => void) | null = null;
let busy = false; // a try/steal request is in flight
let queued: AbortController | null = null; // a blocking request waiting for the active tab to go away
let inCall = false;

bc?.addEventListener("message", (e) => {
  if (e.data?.type === "in-call") useTab.setState({ otherInCall: !!e.data.on });
  else if (e.data?.type === "query" && inCall) bc.postMessage({ type: "in-call", on: true });
});
bc?.postMessage({ type: "query" });

/** The active tab tells the others whether it is on a call (they disable "Use here"). */
export function announceCall(on: boolean) {
  inCall = on;
  bc?.postMessage({ type: "in-call", on });
}

function granted(lock: Lock | null) {
  useTab.setState({ state: "active", otherInCall: false });
  void lock;
  return new Promise<void>((res) => {
    release = () => {
      release = null;
      res();
    };
  });
}

/** Wait (no timeout) for the lock: this tab takes over by itself when the active tab closes. */
function wait() {
  if (!supported || release || queued) return;
  const ac = new AbortController();
  queued = ac;
  navigator.locks
    .request(NAME, { signal: ac.signal }, (lock) => {
      queued = null;
      return granted(lock);
    })
    .catch(() => {
      // aborted by us (steal / sign-out), or our lock was stolen by "Use here" in another tab
      queued = null;
      if (ac.signal.aborted) return;
      release = null;
      useTab.setState({ state: "other" });
      wait();
    });
}

function hold(steal: boolean, retries = 0) {
  if (!supported || release || busy) return;
  if (steal) {
    queued?.abort();
    queued = null;
  }
  busy = true;
  navigator.locks
    .request(NAME, steal ? { steal: true } : { ifAvailable: true }, (lock) => {
      busy = false;
      if (!lock) {
        // A reload can race the old page's lock release: look again shortly before giving up.
        if (retries < 3) setTimeout(() => hold(false, retries + 1), 400);
        else {
          useTab.setState({ state: "other" });
          wait();
        }
        return;
      }
      return granted(lock);
    })
    .catch(() => {
      // Our lock was stolen by "Use here" in another tab (AbortError): queue to get it back when that tab goes.
      release = null;
      busy = false;
      useTab.setState({ state: "other" });
      wait();
    });
}

/** Claim the phone for this tab (call when signed in). Idempotent. */
export const claimPhone = () => hold(false);
/** Signed out: let go so another tab can use the phone. */
export function releasePhone() {
  release?.();
  queued?.abort();
  queued = null;
  if (supported) useTab.setState({ state: "pending" });
}
/** "Use here": take over from the other tab (the other tab's call, if any, defers its own teardown). */
export const takeOverPhone = () => hold(true);
