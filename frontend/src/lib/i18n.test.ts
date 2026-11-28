import { describe, expect, it } from "vitest";
import { formatMessage, isRtl, resolveLanguage, setLanguage, t, tRich } from "./i18n";

describe("formatMessage (ICU-lite)", () => {
  it("interpolates params and leaves unknown ones visible", () => {
    expect(formatMessage("Hi {name}, {x}", { name: "Ann" })).toBe("Hi Ann, {x}");
  });
  it("handles plural with =0, one, other and #", () => {
    const m = "{n, plural, =0 {No items} one {# item} other {# items}}";
    expect(formatMessage(m, { n: 0 })).toBe("No items");
    expect(formatMessage(m, { n: 1 })).toBe("1 item");
    expect(formatMessage(m, { n: 1234 })).toBe("1,234 items");
  });
  it("uses the locale's plural categories", () => {
    const m = "{n, plural, one {# fichier} other {# fichiers}}";
    expect(formatMessage(m, { n: 0 }, "fr")).toBe("0 fichier"); // French: 0 is singular
    expect(formatMessage(m, { n: 2 }, "fr")).toBe("2 fichiers");
    const ar = "{n, plural, zero {z} one {o} two {tw} few {f} many {m} other {ot}}";
    expect([0, 1, 2, 3, 11, 100].map((n) => formatMessage(ar, { n }, "ar"))).toEqual(["z", "o", "tw", "f", "m", "ot"]);
  });
  it("handles select and nested params", () => {
    const m = "{kind, select, in {From {who}} other {To {who}}}";
    expect(formatMessage(m, { kind: "in", who: "Bob" })).toBe("From Bob");
    expect(formatMessage(m, { kind: "out", who: "Bob" })).toBe("To Bob");
  });
});

describe("t()", () => {
  it("renders English and falls back to the key when unknown", async () => {
    await setLanguage("en");
    expect(t("nav.phone")).toBe("Phone");
    expect(t("nav.missedBadge", { count: 3 })).toBe("3 missed");
    expect(t("no.such.key" as never)).toBe("no.such.key");
  });
  it("pseudo locale accents literals, keeps params, and is longer", async () => {
    await setLanguage("en-XA");
    const out = t("incoming.forLine", { line: "Home" });
    expect(out).toContain("Home");
    expect(out).toContain("Ƒ");
    expect(out.length).toBeGreaterThan("For Home line".length * 1.25);
    await setLanguage("en");
  });
  it("tRich substitutes nodes", async () => {
    await setLanguage("en");
    const node = tRich("login.firstRun", { user: "u", pass: { x: 1 } as never }) as { props: { children: unknown[] } };
    expect(node.props.children[0]).toBe("First run: sign in as u / ");
  });
  it("tRich strips NUL from string params so they cannot name a node slot", async () => {
    await setLanguage("en");
    const node = tRich("login.firstRun", { user: "\u0000pass\u0000", pass: { x: 1 } as never }) as { props: { children: unknown[] } };
    expect(node.props.children[0]).toBe("First run: sign in as pass / ");
  });
});

describe("language resolution", () => {
  it("prefers the saved pref, then the browser list, then en", () => {
    expect(resolveLanguage("en-XA", ["en"])).toBe("en-XA");
    expect(resolveLanguage("", ["xx-YY", "en-GB"])).toBe("en");
    expect(resolveLanguage("", ["xx"])).toBe("en");
    expect(resolveLanguage("zz", ["en"])).toBe("en");
  });
  it("never auto-selects the pseudo locale", () => {
    expect(resolveLanguage("", ["en-XA"])).toBe("en");
  });
  it("knows right-to-left languages", () => {
    expect(isRtl("ar")).toBe(true);
    expect(isRtl("he-IL")).toBe(true);
    expect(isRtl("en-XA")).toBe(true);
    expect(isRtl("fr")).toBe(false);
  });
});
