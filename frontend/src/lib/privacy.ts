// "Hide my number for this call": a one-shot flag that adds `X-DialDeck-Privacy: 1` to the next outgoing INVITE.
// The line's own setting (Account > Hide my number) decides what the dialplan does with it (Privacy header or a prefix).
import { create } from "zustand";
import { outgoingHeaders } from "../phone/hooks";
import { linePrivacyMode } from "./intercom";

export { linePrivacyMode };
export const usePrivacy = create<{ on: boolean; toggle: () => void }>((set, get) => ({
  on: false,
  toggle: () => set({ on: !get().on }),
}));

/** Register once at start-up; returns a cleanup. */
export function registerPrivacyHeader(): () => void {
  return outgoingHeaders.add((_number, profileId) => {
    if (!usePrivacy.getState().on || linePrivacyMode(profileId) === "none") return [];
    queueMicrotask(() => usePrivacy.setState({ on: false })); // next call only
    return ["X-DialDeck-Privacy: 1"];
  });
}
