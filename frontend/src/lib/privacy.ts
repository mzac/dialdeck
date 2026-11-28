// "Hide my number for this call": a one-shot flag that adds `X-DialDeck-Privacy: 1` to the next outgoing INVITE.
// The line's own setting (Account > Hide my number) decides what the dialplan does with it (Privacy header or a prefix).
import { create } from "zustand";
import { outgoingHeaders } from "../phone/hooks";
import { linePrivacyMode } from "./intercom";
import { DEFAULT_EMERGENCY, isEmergency, myEmergencyNumbers } from "./policy";

export { linePrivacyMode };
export const usePrivacy = create<{ on: boolean; toggle: () => void }>((set, get) => ({
  on: false,
  toggle: () => set({ on: !get().on }),
}));

/** Register once at start-up; returns a cleanup. */
export function registerPrivacyHeader(): () => void {
  let emergency = DEFAULT_EMERGENCY; // the same list the dial gate uses; the dialplan skips them as well
  void myEmergencyNumbers().then((l) => (emergency = l));
  return outgoingHeaders.add((number, profileId) => {
    if (!usePrivacy.getState().on || linePrivacyMode(profileId) === "none") return [];
    if (isEmergency(number, emergency)) return []; // never hide the caller on an emergency call
    queueMicrotask(() => usePrivacy.setState({ on: false })); // next call only
    return ["X-DialDeck-Privacy: 1"];
  });
}
