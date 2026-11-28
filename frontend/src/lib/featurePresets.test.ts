import { describe, expect, it } from "vitest";
import {
  type FeatureButton,
  PRESETS,
  fillTemplate,
  forwardingCode,
  normalizeTemplate,
  placeholdersOf,
  presetById,
  validTemplate,
  visibleButtons,
} from "./featurePresets";

describe("templates", () => {
  it("validates the charset and length", () => {
    for (const ok of ["600", "*72{number}", "**{ext}", "{slot}", "4242#", "+1555,,1;2"]) expect(validTemplate(ok), ok).toBe(true);
    for (const bad of ["", "  ", "abc", "{foo}", "{number", "7".repeat(33), "sip:7"]) expect(validTemplate(bad), bad).toBe(false);
    expect(validTemplate("* 72 {number}")).toBe(true);
    expect(normalizeTemplate("* 72 {number}")).toBe("*72{number}");
  });
  it("lists distinct placeholders in order", () => {
    expect(placeholdersOf("{ext}{slot}{ext}")).toEqual(["ext", "slot"]);
    expect(placeholdersOf("600")).toEqual([]);
  });
  it("fills placeholders and strips unsafe characters", () => {
    expect(fillTemplate("**{ext}", { ext: "1 0 2" })).toBe("**102");
    expect(fillTemplate("*72{number}", { number: "+1 (555) 123;4" })).toBe("*72+15551234");
    expect(fillTemplate("70{slot}", {})).toBe("70");
  });
});

describe("presets", () => {
  it("every preset button has a valid template", () => {
    for (const p of PRESETS) {
      for (const b of p.buttons) expect(validTemplate(b.template), `${p.id}/${b.label}`).toBe(true);
      for (const c of [p.forwarding.on, p.forwarding.off].filter(Boolean)) expect(validTemplate(c), `${p.id} fwd`).toBe(true);
    }
  });
  it("builds forwarding codes", () => {
    const fp = presetById("freepbx")!;
    expect(forwardingCode(fp, "on", "5551234")).toBe("*725551234");
    expect(forwardingCode(fp, "on", "  ")).toBe("");
    expect(forwardingCode(fp, "off", "")).toBe("*73");
    expect(forwardingCode(presetById("generic")!, "off", "")).toBe("");
  });
});

const b = (o: Partial<FeatureButton> & { id: number }): FeatureButton => ({
  label: "x",
  kind: "dial",
  template: "1",
  profile_id: null,
  contact_id: null,
  where: "both",
  position: 0,
  ...o,
});

describe("visibleButtons", () => {
  const all = [
    b({ id: 1, kind: "dial" }),
    b({ id: 2, kind: "dtmf", where: "incall" }),
    b({ id: 3, kind: "transfer" }),
    b({ id: 4, kind: "pickup", where: "phone", profile_id: 7 }),
    b({ id: 5, kind: "dtmf", contact_id: 9 }),
    b({ id: 6, kind: "dial", where: "incall" }),
  ];
  const ids = (x: FeatureButton[]) => x.map((i) => i.id);
  it("phone shows dial and pickup on the right line", () => {
    expect(ids(visibleButtons(all, { where: "phone", profileId: 7 }))).toEqual([1, 4]);
    expect(ids(visibleButtons(all, { where: "phone", profileId: 8 }))).toEqual([1]);
  });
  it("in-call shows tones and transfers; contact buttons only for that contact", () => {
    expect(ids(visibleButtons(all, { where: "incall", profileId: 1, contactId: null }))).toEqual([2, 3]);
    expect(ids(visibleButtons(all, { where: "incall", profileId: 1, contactId: 9 }))).toEqual([2, 3, 5]);
  });
  it("orders by position then id", () => {
    const l = [b({ id: 1, position: 2 }), b({ id: 2, position: 1 }), b({ id: 3, position: 1 })];
    expect(ids(visibleButtons(l, { where: "phone", profileId: 1 }))).toEqual([2, 3, 1]);
  });
});
