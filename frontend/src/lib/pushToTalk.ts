// Push-to-talk: while muted, holding Space enables the audio sender track; releasing disables it again.
// call.muted stays true (the UI keeps showing Muted); only the track flag changes, so nothing else needs to know.
import { create } from "zustand";
import { phone, usePhone } from "../phone/engine";

export const usePtt = create<{ talking: boolean }>(() => ({ talking: false }));

function audioSenders() {
  return (phone.getPeerConnection()?.getSenders() ?? []).filter((s) => s.track?.kind === "audio");
}

export function canPtt(): boolean {
  const c = usePhone.getState().call;
  return !!c && c.state === "active" && c.muted && !c.held;
}

export function pttStart() {
  if (usePtt.getState().talking || !canPtt()) return;
  audioSenders().forEach((s) => (s.track!.enabled = true));
  usePtt.setState({ talking: true });
}

export function pttStop() {
  if (!usePtt.getState().talking) return;
  usePtt.setState({ talking: false });
  const c = usePhone.getState().call;
  // still muted (or held, or gone): the track goes back to silent; if the user unmuted meanwhile, leave it enabled
  if (!c || c.muted || c.held) audioSenders().forEach((s) => (s.track!.enabled = false));
}

// Never leave the mic open: any change away from "muted and active" ends the talk burst.
usePhone.subscribe((s) => {
  if (usePtt.getState().talking && !(s.call?.muted && s.call.state === "active")) pttStop();
});
