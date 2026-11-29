// Intercom receive side: per-user settings (this device), per-line Alert-Info mode, contact auto-answer flags, the
// incoming interceptor that decides auto-answer, the chime, and the max-duration timer. Pure rules live in alertInfo.ts.
//
// Integrator: call `registerIntercom()` once after sign-in (returns a cleanup) and `refreshIntercomData()` after login
// and whenever a line's settings or a contact flag change. Also `setRingOverride(ringOverrideFor)` from alertInfo.ts.
import { create } from "zustand";
import { api } from "../api";
import { events, incomingInterceptors, type IncomingInterceptor } from "../phone/hooks";
import { logEvent, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { uget, uset } from "./storage";
import {
  type ContactAnswer,
  decideAutoAnswer,
  DEFAULT_INTERCOM,
  forgetHints,
  hintsFromHeaders,
  type IntercomSettings,
  type LineAlertMode,
  rememberHints,
  sameCaller,
} from "./alertInfo";
import { matchContact } from "./contacts";
import { usePtt } from "./pushToTalk";

// ---- settings (per user, stored on this device) ---------------------------------------------------------------------

export const MAX_SECONDS_CHOICES = [15, 30, 60, 120, 300];

export function loadIntercomSettings(): IntercomSettings {
  try {
    const v = JSON.parse(uget("intercom") || "{}") as Partial<IntercomSettings>;
    return {
      mode: v.mode === "all" || v.mode === "listed" ? v.mode : "nobody",
      numbers: Array.isArray(v.numbers) ? v.numbers.filter((n): n is string => typeof n === "string").slice(0, 50) : [],
      contacts: v.contacts === true,
      chime: v.chime !== false,
      muted: v.muted !== false,
      maxSeconds: typeof v.maxSeconds === "number" && v.maxSeconds >= 5 && v.maxSeconds <= 3600 ? v.maxSeconds : DEFAULT_INTERCOM.maxSeconds,
    };
  } catch {
    return { ...DEFAULT_INTERCOM };
  }
}

export const useIntercomSettings = create<IntercomSettings>(() => loadIntercomSettings());
/** Forget the settings in memory (sign-out); they stay stored for their user. */
export const resetIntercomSettings = () => useIntercomSettings.setState({ ...DEFAULT_INTERCOM });
/** Load the signed-in user's stored settings (sign-in). */
export const reloadIntercomSettings = () => useIntercomSettings.setState(loadIntercomSettings());
export function saveIntercomSettings(patch: Partial<IntercomSettings>) {
  const next = { ...useIntercomSettings.getState(), ...patch };
  useIntercomSettings.setState(next);
  uset("intercom", JSON.stringify(next));
}

// ---- server data the decision needs -----------------------------------------------------------------------------------

type Quiet = { days: number[]; start: string; end: string };
type Screening = { blocked: string[]; quietEnabled: boolean; quiet: Quiet[]; timezone: string };
let lineModes = new Map<number, LineAlertMode>();
const privacyModes = new Map<number, PrivacyMode>();
let contactFlags = new Map<number, ContactAnswer>();
let screening: Screening = { blocked: [], quietEnabled: false, quiet: [], timezone: "" };

export type PrivacyMode = "none" | "header" | "prefix";
export const linePrivacyMode = (profileId: number): PrivacyMode => privacyModes.get(profileId) ?? "none";
export function setLinePrivacyMode(profileId: number, mode: PrivacyMode) {
  privacyModes.set(profileId, mode);
}
export const lineAlertMode = (profileId: number): LineAlertMode => lineModes.get(profileId) ?? "off";
export const contactAutoAnswer = (contactId: number): ContactAnswer => contactFlags.get(contactId) ?? "off";
/** Call after saving a line's setting so the next call sees it without a reload. */
export function setLineAlertMode(profileId: number, mode: LineAlertMode) {
  lineModes.set(profileId, mode);
}
export function setContactAutoAnswerCache(contactId: number, mode: ContactAnswer) {
  if (mode === "off") contactFlags.delete(contactId);
  else contactFlags.set(contactId, mode);
}

export async function refreshIntercomData(profileIds: number[] = useApp.getState().profiles.map((p) => p.id)) {
  const [lines, flags, scr] = await Promise.all([
    Promise.all(
      profileIds.map((id) =>
        api
          .get<{ alert_info?: LineAlertMode; cid_privacy?: PrivacyMode }>(`/api/profiles/${id}/settings`)
          .then((s) => {
            privacyModes.set(id, s.cid_privacy === "header" || s.cid_privacy === "prefix" ? s.cid_privacy : "none");
            return [id, s.alert_info === "ring" || s.alert_info === "intercom" ? s.alert_info : "off"] as const;
          })
          .catch(() => [id, "off"] as const),
      ),
    ),
    api.get<Record<string, ContactAnswer>>("/api/contact-flags").catch(() => ({}) as Record<string, ContactAnswer>),
    api
      .get<{ blocked: { number: string }[]; prefs: { quiet_enabled: boolean; quiet: Quiet[]; timezone: string } }>("/api/screening")
      .catch(() => null),
  ]);
  lineModes = new Map(lines);
  contactFlags = new Map(Object.entries(flags).filter(([, v]) => v === "muted" || v === "open").map(([k, v]) => [Number(k), v]));
  if (scr) screening = { blocked: scr.blocked.map((b) => b.number), quietEnabled: scr.prefs.quiet_enabled, quiet: scr.prefs.quiet, timezone: scr.prefs.timezone };
}

/** Is the blocked list hit? Entries are digits, a trailing "*" makes a prefix. */
export function isBlocked(number: string, blocked = screening.blocked): boolean {
  const d = number.replace(/\D/g, "");
  return blocked.some((b) => (b.endsWith("*") ? !!d && d.startsWith(b.slice(0, -1)) : sameCaller(b, number)));
}

/** Quiet hours right now? Days are 0 = Monday; a window that ends before it starts runs overnight. */
export function inQuietHours(s: Pick<Screening, "quietEnabled" | "quiet" | "timezone"> = screening, at = new Date()): boolean {
  if (!s.quietEnabled || !s.quiet.length) return false;
  let weekday = (at.getDay() + 6) % 7;
  let hhmm = `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
  if (s.timezone) {
    try {
      const p = Object.fromEntries(
        new Intl.DateTimeFormat("en-GB", { timeZone: s.timezone, weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
          .formatToParts(at)
          .map((x) => [x.type, x.value]),
      );
      weekday = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(p.weekday as string);
      hhmm = `${p.hour}:${p.minute}`;
    } catch {
      /* unknown zone: fall back to local time */
    }
  }
  const prev = (weekday + 6) % 7;
  return s.quiet.some((w) =>
    w.start < w.end ? w.days.includes(weekday) && hhmm >= w.start && hhmm < w.end : (w.days.includes(weekday) && hhmm >= w.start) || (w.days.includes(prev) && hhmm < w.end),
  );
}

// ---- chime ------------------------------------------------------------------------------------------------------------

/** Two short tones (about 0.8 s). Best effort: a locked AudioContext just stays silent. */
export function playChime() {
  try {
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new AC();
    const t0 = ctx.currentTime;
    [880, 660].forEach((f, i) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + i * 0.4);
      g.gain.exponentialRampToValueAtTime(0.25, t0 + i * 0.4 + 0.03);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + i * 0.4 + 0.35);
      o.connect(g).connect(ctx.destination);
      o.start(t0 + i * 0.4);
      o.stop(t0 + i * 0.4 + 0.38);
    });
    window.setTimeout(() => void ctx.close(), 1200);
  } catch {
    /* no audio */
  }
}

// ---- auto-answered calls ----------------------------------------------------------------------------------------------

export type IntercomCall = { kind: "intercom" | "contact"; maxSeconds: number };
export const useIntercom = create<{ calls: Record<string, IntercomCall> }>(() => ({ calls: {} }));
const timers = new Map<string, number>();

const interceptor: IncomingInterceptor = (call, headers) => {
  const hints = hintsFromHeaders(headers);
  const contact = matchContact(call.remote)?.contact;
  const settings = useIntercomSettings.getState();
  const d = decideAutoAnswer({
    hints,
    lineMode: lineAlertMode(call.profileId),
    settings,
    number: call.remote,
    isContact: !!contact,
    contactFlag: contact ? contactAutoAnswer(contact.id) : "off",
    otherCalls: usePhone.getState().calls.some((c) => c.id !== call.id && c.state !== "ended"),
    dnd: usePhone.getState().dnd,
    quiet: inQuietHours(),
    blocked: isBlocked(call.remote),
    visible: document.visibilityState === "visible",
  });
  const wanted = hints.autoAnswer || (contact && contactAutoAnswer(contact.id) !== "off");
  if (wanted) logEvent(d.kind ? `${d.kind} auto-answer from ${call.remote} (${d.muted ? "muted" : "mic open"})` : `not auto-answering ${call.remote}: ${d.reason}`);
  if (hints.ring === "normal" && !hints.pattern && !d.kind) return;
  rememberHints(call.id, hints, d.kind !== null);
  if (!d.kind) return hints.pattern ? { ringPattern: hints.pattern } : undefined;
  useIntercom.setState((s) => ({ calls: { ...s.calls, [call.id]: { kind: d.kind!, maxSeconds: settings.maxSeconds } } }));
  if (d.afterMs > 0) playChime();
  const stillOk = () => !usePhone.getState().dnd && !inQuietHours() && !isBlocked(call.remote);
  return { autoAnswer: { afterMs: d.afterMs, muted: d.muted, stillOk }, silent: true, badge: "Intercom", ringPattern: hints.pattern };
};

/** Stop the max-duration timer of a call the user took over. */
function releaseLimit(id: string) {
  const t = timers.get(id);
  if (t) window.clearTimeout(t);
  timers.delete(id);
}

function dropCall(id: string) {
  const t = timers.get(id);
  if (t) window.clearTimeout(t);
  timers.delete(id);
  forgetHints(id);
  useIntercom.setState((s) => {
    if (!(id in s.calls)) return s;
    const { [id]: _gone, ...rest } = s.calls;
    return { calls: rest };
  });
}

/** Register the interceptor and the max-duration timer. Returns a cleanup. */
export function registerIntercom(): () => void {
  const offI = incomingInterceptors.add(interceptor, 10);
  const offA = events.on("answered", (call) => {
    const ic = useIntercom.getState().calls[call.id];
    if (!ic || timers.has(call.id)) return;
    timers.set(
      call.id,
      window.setTimeout(() => {
        logEvent(`intercom: maximum duration reached, hanging up ${call.remote}`);
        phone.hangup(call.id);
      }, ic.maxSeconds * 1000),
    );
  });
  const offE = events.on("ended", (call) => dropCall(call.id));
  // The user took over (unmuted, or Space/Talk push-to-talk): that is a normal call now, so the limit no longer applies.
  const wasMuted = new Set<string>();
  const stopTakenOver = () => {
    for (const c of usePhone.getState().calls) {
      if (!timers.has(c.id)) continue;
      if (c.muted) wasMuted.add(c.id);
      else if (wasMuted.has(c.id)) releaseLimit(c.id);
    }
  };
  const offS = usePhone.subscribe(stopTakenOver);
  const offP = usePtt.subscribe((p) => {
    if (p.talking) [...timers.keys()].forEach(releaseLimit);
  });
  return () => {
    offS();
    offP();
    offI();
    offA();
    offE();
  };
}

// ---- contact flag API -------------------------------------------------------------------------------------------------

export async function loadContactFlags(): Promise<Record<string, ContactAnswer>> {
  return api.get<Record<string, ContactAnswer>>("/api/contact-flags");
}
export async function saveContactAutoAnswer(contactId: number, mode: ContactAnswer): Promise<void> {
  await api.put(`/api/contact-flags/${contactId}`, { auto_answer: mode });
  setContactAutoAnswerCache(contactId, mode);
}
