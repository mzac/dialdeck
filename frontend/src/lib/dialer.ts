// Dialer state shared by the Dialer screen and the global keyboard handler.
import { create } from "zustand";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

/** Like a phone's field-test code: dial this and press call to open diagnostics. */
export const DIAG_CODE = "*3001#12345#*";

export const useDialer = create<{ number: string; setNumber: (n: string | ((p: string) => string)) => void }>((set) => ({
  number: "",
  setNumber: (n) => set((s) => ({ number: typeof n === "function" ? n(s.number) : n })),
}));

export type Upstream = "ok" | "rejected" | "down" | "unknown";

export function upstreamState(): Upstream {
  const { status, activeProfileId } = useApp.getState();
  const u = status?.profiles.find((p) => p.id === activeProfileId)?.upstream;
  if (!u || u === "Unknown") return "unknown";
  return u === "Registered" ? "ok" : u === "Rejected" ? "rejected" : "down";
}

export const lastDialled = () => usePhone.getState().recents.find((r) => r.direction === "out")?.remote ?? "";

/** Can the call button do something right now? */
export function canCallNow(number: string) {
  if (number === DIAG_CODE) return true;
  if (!number) return !!lastDialled();
  const up = upstreamState();
  return usePhone.getState().reg === "registered" && up !== "rejected" && up !== "down";
}

/** F2: the dialer registers the emergency-confirm gate here so every way of calling (button, Enter, shortcuts) passes it. */
let dialGate: ((number: string) => Promise<boolean>) | null = null;
export const setDialGate = (g: typeof dialGate) => {
  dialGate = g;
};

/** Call button: empty → bring back the last number (like iPhone); diag code → diagnostics. */
export function pressCall() {
  const { number, setNumber } = useDialer.getState();
  if (!canCallNow(number)) return;
  if (number === DIAG_CODE) {
    setNumber("");
    useApp.getState().setPage("diag");
  } else if (!number) {
    setNumber(lastDialled());
  } else {
    const go = () => {
      setNumber("");
      void phone.dial(number);
    };
    if (dialGate) void dialGate(number).then((ok) => ok && go());
    else go();
  }
}
