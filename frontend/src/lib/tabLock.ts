// One active DialDeck tab per browser (Web Locks). Two tabs registering the same phone would both ring and fight over
// the microphone. Browsers without Web Locks simply skip this and behave as before.
import { create } from "zustand";

const NAME = "dialdeck-phone";
const supported = typeof navigator !== "undefined" && !!navigator.locks?.request;

/** pending: still asking · active: this tab owns the phone · other: another tab does */
export const useTab = create<{ state: "pending" | "active" | "other" }>(() => ({ state: supported ? "pending" : "active" }));

let release: (() => void) | null = null;
let busy = false;

function hold(steal: boolean, retries = 0) {
  if (!supported || release || busy) return;
  busy = true;
  navigator.locks
    .request(NAME, steal ? { steal: true } : { ifAvailable: true }, (lock) => {
      busy = false;
      if (!lock) {
        // A reload can race the old page's lock release: look again shortly before giving up.
        if (retries < 3) setTimeout(() => hold(false, retries + 1), 400);
        else useTab.setState({ state: "other" });
        return;
      }
      useTab.setState({ state: "active" });
      return new Promise<void>((res) => {
        release = () => {
          release = null;
          res();
        };
      });
    })
    .catch(() => {
      // Our lock was stolen by "Use here" in another tab (AbortError).
      release = null;
      busy = false;
      useTab.setState({ state: "other" });
    });
}

/** Claim the phone for this tab (call when signed in). Idempotent. */
export const claimPhone = () => hold(false);
/** Signed out: let go so another tab can use the phone. */
export function releasePhone() {
  release?.();
  if (supported) useTab.setState({ state: "pending" });
}
/** "Use here": take over from the other tab. */
export const takeOverPhone = () => hold(true);
