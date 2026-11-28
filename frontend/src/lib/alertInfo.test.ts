import { parsePattern } from "./ringStyle";
import { beforeEach, describe, expect, it } from "vitest";
import {
  DEFAULT_INTERCOM,
  decideAutoAnswer,
  type DecideInput,
  forgetHints,
  hintsFromHeaders,
  PATTERN_MS,
  parseAlertInfo,
  rememberHints,
  ringOverrideFor,
  sameCaller,
  setRingMap,
} from "./alertInfo";

describe("parseAlertInfo", () => {
  it("reads nothing from an empty or URI-only header", () => {
    expect(parseAlertInfo([])).toMatchObject({ autoAnswer: false, ring: "normal" });
    expect(parseAlertInfo(["<http://intercom.example.com/auto-answer>"])).toMatchObject({ autoAnswer: false, intercom: false });
  });
  it("detects the common auto-answer variants", () => {
    for (const v of [
      "<http://x>;info=alert-autoanswer",
      "info=alert-autoanswer",
      "Auto Answer",
      "Ring Answer",
      "<sip:x>;info=intercom",
      "<http://x>;answer-after=0",
      "info=Auto-Answer",
    ])
      expect(parseAlertInfo([v]).autoAnswer, v).toBe(true);
  });
  it("reads answer-after as a capped delay", () => {
    expect(parseAlertInfo(["<sip:x>;answer-after=3"])).toMatchObject({ autoAnswer: true, delayMs: 3000 });
    expect(parseAlertInfo(["", "<sip:x>;answer-after=0"]).delayMs).toBe(0);
    expect(parseAlertInfo(["<sip:x>;answer-after=9999"]).delayMs).toBe(10000);
  });
  it("maps internal and external hints and Bellcore tones to patterns", () => {
    expect(parseAlertInfo(["<http://x>;info=alert-internal"])).toMatchObject({ ring: "internal", pattern: "double", autoAnswer: false });
    expect(parseAlertInfo(["<http://x>;info=alert-external"])).toMatchObject({ ring: "external", pattern: "single" });
    expect(parseAlertInfo(["<http://x>;info=Bellcore-dr3"]).pattern).toBe("triple");
  });
  it("handles lists and control characters", () => {
    expect(parseAlertInfo(["<http://a>;info=alert-internal, <http://b>;answer-after=0\r\n"])).toMatchObject({ ring: "internal", autoAnswer: true });
  });
  it("prefers the dialplan's copies but reads standard names too", () => {
    const h = { get: () => undefined, getAll: (n: string) => (n.toLowerCase() === "call-info" ? ["<sip:x>;answer-after=0"] : []) };
    expect(hintsFromHeaders(h).autoAnswer).toBe(true);
  });
});

const base: DecideInput = {
  hints: parseAlertInfo(["<http://x>;info=alert-autoanswer"]),
  lineMode: "intercom",
  settings: { ...DEFAULT_INTERCOM, mode: "all" },
  number: "1001",
  isContact: false,
  contactFlag: "off",
  otherCalls: false,
  dnd: false,
  quiet: false,
  blocked: false,
  visible: true,
};

describe("decideAutoAnswer", () => {
  it("answers muted after the chime when everything allows it", () => {
    expect(decideAutoAnswer(base)).toMatchObject({ kind: "intercom", muted: true, afterMs: 1000 });
  });
  it("adds the PBX's delay and drops the chime when turned off", () => {
    const hints = parseAlertInfo(["<sip:x>;answer-after=2"]);
    expect(decideAutoAnswer({ ...base, hints, settings: { ...base.settings, chime: false, muted: false } })).toMatchObject({ afterMs: 2000, muted: false });
  });
  it("never answers when busy, DND, quiet hours or blocked", () => {
    for (const k of ["otherCalls", "dnd", "quiet", "blocked"] as const) expect(decideAutoAnswer({ ...base, [k]: true }).kind, k).toBeNull();
    expect(decideAutoAnswer({ ...base, otherCalls: true, contactFlag: "open" }).kind).toBeNull();
  });
  it("needs the line to be set to intercom, and the user to allow it", () => {
    expect(decideAutoAnswer({ ...base, lineMode: "ring" }).kind).toBeNull();
    expect(decideAutoAnswer({ ...base, lineMode: "off" }).kind).toBeNull();
    expect(decideAutoAnswer({ ...base, settings: { ...base.settings, mode: "nobody" } }).kind).toBeNull();
  });
  it("honours the allow list and contacts", () => {
    const listed = { ...DEFAULT_INTERCOM, mode: "listed" as const, numbers: ["1001"] };
    expect(decideAutoAnswer({ ...base, settings: listed }).kind).toBe("intercom");
    expect(decideAutoAnswer({ ...base, settings: listed, number: "1002" }).kind).toBeNull();
    expect(decideAutoAnswer({ ...base, settings: { ...listed, contacts: true }, number: "1002", isContact: true }).kind).toBe("intercom");
  });
  it("answers a contact flagged for auto-answer, open only when asked", () => {
    const plain = { ...base, hints: parseAlertInfo([]), contactFlag: "muted" as const };
    expect(decideAutoAnswer(plain)).toMatchObject({ kind: "contact", muted: true });
    expect(decideAutoAnswer({ ...plain, contactFlag: "open" })).toMatchObject({ kind: "contact", muted: false });
    expect(decideAutoAnswer({ ...plain, contactFlag: "off" }).kind).toBeNull();
  });
  it("the contact route needs the line on intercom and the user's intercom setting not nobody", () => {
    const plain = { ...base, hints: parseAlertInfo([]), contactFlag: "open" as const };
    for (const lineMode of ["off", "ring"] as const) expect(decideAutoAnswer({ ...plain, lineMode }).kind, lineMode).toBeNull();
    expect(decideAutoAnswer({ ...plain, settings: { ...base.settings, mode: "nobody" } }).kind).toBeNull();
    for (const mode of ["all", "listed"] as const) {
      expect(decideAutoAnswer({ ...plain, settings: { ...base.settings, mode } }).kind, mode).toBe("contact");
    }
  });
  it("never opens the mic while the app is not in the foreground", () => {
    const hidden = { ...base, visible: false, settings: { ...base.settings, muted: false } };
    expect(decideAutoAnswer(hidden)).toMatchObject({ kind: "intercom", muted: true });
    expect(decideAutoAnswer({ ...hidden, hints: parseAlertInfo([]), contactFlag: "open" })).toMatchObject({ kind: "contact", muted: true });
    expect(decideAutoAnswer({ ...base, settings: { ...base.settings, muted: false } }).muted).toBe(false);
  });
});

describe("sameCaller", () => {
  it("matches national and international forms", () => {
    expect(sameCaller("+1 555 123 4567", "5551234567")).toBe(true);
    expect(sameCaller("1001", "1001")).toBe(true);
    expect(sameCaller("1001", "2001")).toBe(false);
    expect(sameCaller("101", "5551230101")).toBe(false);
  });
});

describe("ringOverrideFor", () => {
  beforeEach(() => {
    setRingMap({ internal: "builtin:office", external: "" });
    forgetHints("c1");
  });
  it("maps internal calls to their own ringtone and pattern", () => {
    rememberHints("c1", parseAlertInfo(["<http://x>;info=alert-internal"]));
    expect(ringOverrideFor({ id: "c1" })).toEqual({ pattern: PATTERN_MS.double, ringtone: "builtin:office" });
  });
  it("is silent for auto-answered calls and empty for unknown ones", () => {
    rememberHints("c1", parseAlertInfo(["<http://x>;info=alert-autoanswer"]), true);
    expect(ringOverrideFor({ id: "c1" })).toEqual({ silent: true });
    expect(ringOverrideFor({ id: "zzz" })).toBeUndefined();
  });
  it("emits patterns that ringStyle's parser accepts", () => {
    for (const ms of Object.values(PATTERN_MS)) expect(parsePattern(ms)).toBeTruthy();
    expect(parsePattern(PATTERN_MS.double)).toEqual([300, 150, 300]);
  });
});
