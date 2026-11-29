// Alert-Info / Call-Info parsing (distinctive ring, intercom and auto-answer hints) and the pure auto-answer decision.
// No SIP.js or React here, so it is unit-tested. The stateful glue (settings, banner, interceptor) is in intercom.ts.
//
// The dialplan filters the caller's `Alert-Info` and `Call-Info` and hands them to the browser leg as
// `X-DialDeck-Alert-Info` and `X-DialDeck-Call-Info` (only when the line's Alert-Info setting is not "off"). We read
// those first and still understand the standard names for direct SIP setups.
import type { Call } from "../phone/engine";
import { uget, uset } from "./storage";
import type { InviteHeaders } from "../phone/hooks";

export type RingKind = "internal" | "external" | "normal";
export type AlertHints = {
  ring: RingKind;
  pattern?: "single" | "double" | "triple"; // from `internal`/`external` or a Bellcore-drN hint
  autoAnswer: boolean; // any auto-answer / intercom signal
  delayMs: number; // from answer-after=N (seconds), 0 when absent
  intercom: boolean; // the caller says "intercom" explicitly
};

export const NO_HINTS: AlertHints = { ring: "normal", autoAnswer: false, delayMs: 0, intercom: false };
const MAX_DELAY_S = 10; // a bigger answer-after is capped: nobody should be listened to after a long silent wait
const MAX_LEN = 512; // header text is cut before parsing

/** Header lines that can carry a hint, in priority order (our filtered copies first). */
export const HINT_HEADERS = ["X-DialDeck-Alert-Info", "Alert-Info", "X-DialDeck-Call-Info", "Call-Info"] as const;

/** Parse Alert-Info and Call-Info header values (any number of lines, each possibly a comma-separated list). */
export function parseAlertInfo(values: string[]): AlertHints {
  // Only the parameters count, never the URI: `<http://intercom.example.com/x>` is not an intercom call.
  // eslint-disable-next-line no-control-regex
  const flat = values.join(" ,").replace(/[\x00-\x1f]/g, " ").slice(0, MAX_LEN).toLowerCase();
  const text = flat
    .split(",")
    .map((e) => e.replace(/<[^>]*>/g, " ").replace(/^\s*[a-z][a-z0-9+.-]*:[^;\s]*/, " "))
    .join(" ; ");
  if (!text.replace(/[;\s]/g, "")) return NO_HINTS;
  const hints: AlertHints = { ...NO_HINTS };

  // Auto-answer signals: Cisco/Yealink `info=alert-autoanswer`, Polycom `Ring Answer`/`Auto Answer`,
  // Grandstream/Snom `answer-after=N`, and the plain `intercom` / `info=intercom` / `alert-intercom`.
  if (/alert-?autoanswer|auto[ _-]?answer|ring[ _-]?answer|\binfo\s*=\s*"?auto/.test(text)) hints.autoAnswer = true;
  if (/\bintercom\b|alert-?intercom/.test(text)) {
    hints.autoAnswer = true;
    hints.intercom = true;
  }
  const after = /answer-?after\s*=\s*"?(\d{1,4})/.exec(text);
  if (after) {
    hints.autoAnswer = true;
    hints.delayMs = Math.min(Number(after[1]), MAX_DELAY_S) * 1000;
  }

  // Distinctive ring.
  if (/alert-?internal|\binfo\s*=\s*"?internal|\binternal\b/.test(text)) {
    hints.ring = "internal";
    hints.pattern = "double";
  } else if (/alert-?external|\binfo\s*=\s*"?external|\bexternal\b/.test(text)) {
    hints.ring = "external";
    hints.pattern = "single";
  }
  const dr = /bellcore-?dr([1-5])/.exec(text); // distinctive-ring tones: dr1 = normal, dr2 = double, dr3 = triple
  if (dr && !hints.pattern) hints.pattern = dr[1] === "2" ? "double" : dr[1] === "3" ? "triple" : "single";
  return hints;
}

export function hintsFromHeaders(h: InviteHeaders): AlertHints {
  const vals: string[] = [];
  for (const name of HINT_HEADERS) vals.push(...h.getAll(name));
  return parseAlertInfo(vals);
}

// ---- auto-answer decision --------------------------------------------------------------------------------------------

export type LineAlertMode = "off" | "ring" | "intercom";
export type IntercomMode = "nobody" | "listed" | "all";
export type IntercomSettings = {
  mode: IntercomMode; // who may auto-answer you (off by default)
  numbers: string[]; // used by "listed"
  contacts: boolean; // "listed" also admits anyone in your contacts
  chime: boolean; // a short two-tone beep before the call is answered
  muted: boolean; // answer with the microphone muted (default)
  maxSeconds: number; // hang up an auto-answered call after this long
};
export const DEFAULT_INTERCOM: IntercomSettings = { mode: "nobody", numbers: [], contacts: false, chime: true, muted: true, maxSeconds: 60 };
export const CHIME_MS = 1000;

export type ContactAnswer = "off" | "muted" | "open";
export type DecideInput = {
  hints: AlertHints;
  lineMode: LineAlertMode;
  settings: IntercomSettings;
  number: string;
  isContact: boolean;
  contactFlag: ContactAnswer; // the matched contact's auto-answer setting (#47)
  otherCalls: boolean; // another call is up or ringing
  dnd: boolean;
  quiet: boolean; // quiet hours are on right now
  blocked: boolean; // the caller is on the block list
  visible: boolean; // the app is in the foreground (document.visibilityState === "visible")
};
export type Decision = {
  kind: "intercom" | "contact" | null;
  afterMs: number;
  muted: boolean;
  reason: string; // why not, when kind is null (for the debug log)
};
const NONE = (reason: string): Decision => ({ kind: null, afterMs: 0, muted: true, reason });

const digitsOf = (s: string) => s.replace(/\D/g, "");
/** Same number, allowing a national/international difference (the shorter one, at least 7 digits, is the tail of the other). */
export function sameCaller(a: string, b: string): boolean {
  const x = a.trim().toLowerCase();
  const y = b.trim().toLowerCase();
  if (!x || !y) return false;
  if (x === y) return true;
  if (/[a-z*#]/.test(x) || /[a-z*#]/.test(y)) return false;
  const dx = digitsOf(x);
  const dy = digitsOf(y);
  if (!dx || !dy) return false;
  if (dx === dy) return true;
  const [s, l] = dx.length <= dy.length ? [dx, dy] : [dy, dx];
  return s.length >= 7 && l.endsWith(s);
}

export function allowedByList(s: IntercomSettings, number: string, isContact: boolean): boolean {
  if (s.mode === "all") return true;
  if (s.mode !== "listed") return false;
  return (s.contacts && isContact) || s.numbers.some((n) => sameCaller(n, number));
}

/**
 * Should this incoming call be answered by itself, and how? Never when another call is up, Do Not Disturb or quiet
 * hours are on, or the caller is blocked. Both routes need the user's opt-ins; the caller's number is only a filter
 * (it is spoofable) and never an opt-in:
 *  - the PBX asks for it (Alert-Info/Call-Info) AND the line is set to "intercom" AND the user allows this caller;
 *  - the caller is a contact with auto-answer switched on (#47) AND the line is set to "intercom" AND the user's
 *    intercom setting is not "nobody".
 * The microphone stays muted unless the user opted out (intercom) or the contact is set to "open", and is always muted
 * while the app is not in the foreground.
 */
export function decideAutoAnswer(i: DecideInput): Decision {
  if (i.otherCalls) return NONE("another call is active");
  if (i.dnd) return NONE("do not disturb");
  if (i.quiet) return NONE("quiet hours");
  if (i.blocked) return NONE("blocked caller");
  const chime = i.settings.chime ? CHIME_MS : 0;
  const lineOk = i.lineMode === "intercom";
  const onList = allowedByList(i.settings, i.number, i.isContact);
  if (i.hints.autoAnswer && lineOk && onList) {
    return { kind: "intercom", afterMs: chime + i.hints.delayMs, muted: i.settings.muted || !i.visible, reason: "" };
  }
  if (i.contactFlag !== "off" && lineOk && i.settings.mode !== "nobody") {
    // contacts that ring in always get the beep, so nobody is surprised by an open line
    return { kind: "contact", afterMs: CHIME_MS, muted: i.contactFlag !== "open" || !i.visible, reason: "" };
  }
  if (i.hints.autoAnswer || i.contactFlag !== "off") {
    if (!lineOk) return NONE("line is not set to intercom");
    if (i.settings.mode === "nobody") return NONE("intercom is off");
    return NONE("caller not on the intercom list");
  }
  return NONE("not an intercom call");
}

// ---- distinctive ring --------------------------------------------------------------------------------------------------

/** Named cadences as vibrate/flash patterns in ms (the single place that maps them; ringStyle.parsePattern reads them). */
export const PATTERN_MS: Record<NonNullable<AlertHints["pattern"]>, string> = {
  single: "600",
  double: "300,150,300",
  triple: "200,100,200,100,200",
};

/** `pattern` is a comma-separated vibrate pattern in ms, the format `setRingOverride` (ringStyle.ts) expects. */
export type RingOverride = { pattern?: string; silent?: boolean; ringtone?: string };
export type RingMap = { internal: string; external: string }; // ringtone ids ("" = the default tone)
let ringMap: RingMap = readRingMap();

function readRingMap(): RingMap {
  try {
    const v = JSON.parse(uget("alertRing") || "{}") as Partial<RingMap>;
    return { internal: typeof v.internal === "string" ? v.internal : "", external: typeof v.external === "string" ? v.external : "" };
  } catch {
    return { internal: "", external: "" };
  }
}
export const getRingMap = () => ringMap;
/** Forget the ring map in memory (sign-out); it stays stored for its user. */
export const resetRingMap = () => {
  ringMap = { internal: "", external: "" };
};
/** Load the signed-in user's stored ring map (sign-in). */
export const reloadRingMap = () => {
  ringMap = readRingMap();
};
export function setRingMap(m: RingMap) {
  ringMap = m;
  uset("alertRing", JSON.stringify(m));
}

// Hints of the calls that are ringing now, by call id (the interceptor runs before the ringtone starts).
const byCall = new Map<string, AlertHints>();
const silentCalls = new Set<string>();
export function rememberHints(callId: string, h: AlertHints, silent = false) {
  if (byCall.size > 20) byCall.clear();
  byCall.set(callId, h);
  if (silent) silentCalls.add(callId);
  else silentCalls.delete(callId);
}
export function forgetHints(callId: string) {
  byCall.delete(callId);
  silentCalls.delete(callId);
}

/**
 * What the ringtone should do for this call. The integrator wires it up with `setRingOverride(ringOverrideFor)`
 * (exported by tones.ts / lib/ringStyle.ts). Internal and external calls may get different ringtones (#49), and an
 * auto-answered call is silent (the chime is played by intercom.ts).
 */
export function ringOverrideFor(call: Pick<Call, "id">): RingOverride | undefined {
  const h = byCall.get(call.id);
  if (!h) return undefined;
  const out: RingOverride = {};
  if (h.pattern) out.pattern = PATTERN_MS[h.pattern];
  if (silentCalls.has(call.id)) out.silent = true;
  const tone = h.ring === "internal" ? ringMap.internal : h.ring === "external" ? ringMap.external : "";
  if (tone) out.ringtone = tone;
  return out.pattern || out.silent || out.ringtone ? out : undefined;
}
