// Dialer state shared by the Dialer screen and the global keyboard handler.
import { create } from "zustand";
import { api } from "../api";
import { splitPostDial } from "../phone/dtmf";
import { phone, usePhone } from "../phone/engine";
import { toast } from "./toast";
import { useApp } from "../store";
import { t } from "./i18n";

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
/** Run a number through the same gate the call button uses (emergency confirm, microphone primer). True when no gate is set. */
export const passDialGate = (number: string): Promise<boolean> => (dialGate ? dialGate(number) : Promise.resolve(true));

/** Call button: empty → bring back the last number (like iPhone); diag code → diagnostics.
 * `profileId`: place this one call on that line instead of the active one (#30). */
export function pressCall(profileId?: number) {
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
      void phone.dial(number, profileId);
    };
    // the emergency gate looks at the number to ring, not at the tones after it
    const ring = splitPostDial(number).number;
    if (dialGate) void dialGate(ring).then((ok) => ok && go());
    else go();
  }
}

type VoicemailBox = { profile_id: number; number: string };

/** #27: the voicemail number saved for a line (Accounts, edit, Voicemail number); "" when none. */
export async function voicemailNumberFor(profileId: number | null): Promise<string> {
  if (profileId === null) return "";
  try {
    const all = await api.get<VoicemailBox[]>("/api/voicemail");
    return all.find((b) => b.profile_id === profileId)?.number ?? "";
  } catch {
    return "";
  }
}

/** #27: long-press 1 on the dialer. Dials the active line's voicemail number (asks before holding a live call). */
export async function dialVoicemail() {
  const pid = useApp.getState().activeProfileId;
  const n = await voicemailNumberFor(pid);
  if (!n) {
    toast(t("shell.dialer.noVoicemail"), { tone: "info" });
    return;
  }
  void phone.dialConfirm(n, pid ?? undefined);
}
