import { describe, expect, it } from "vitest";
import arCore from "../i18n/ar/core.json";
import { AUTO_LOCALES, formatLocale, formatMessage, intlLocale, isRtl, LANGUAGES, resolveLanguage, setLanguage, t, tRich } from "./i18n";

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

describe("languages", () => {
  it("lists the five beta languages after English, each marked beta", () => {
    expect(LANGUAGES.map((l) => l.code).slice(0, 6)).toEqual(["en", "fr", "es", "de", "pt-BR", "ar"]);
    expect(LANGUAGES.filter((l) => l.beta).map((l) => l.code)).toEqual(["fr", "es", "de", "pt-BR", "ar"]);
    expect(LANGUAGES.find((l) => l.code === "fr")!.name).toBe("Français (beta)");
    expect(LANGUAGES[0]!.name).toBe("English");
  });
  it("maps regional browser languages onto the supported ones", () => {
    AUTO_LOCALES.add("pt-BR").add("fr").add("ar");
    try {
      expect(resolveLanguage("", ["pt-PT"])).toBe("pt-BR");
      expect(resolveLanguage("", ["pt"])).toBe("pt-BR");
      expect(resolveLanguage("", ["fr-CA"])).toBe("fr");
      expect(resolveLanguage("", ["ar-EG"])).toBe("ar");
    } finally {
      AUTO_LOCALES.clear();
    }
    expect(resolveLanguage("pt-BR", ["en"])).toBe("pt-BR");
  });
  it("does not auto-select a beta language whose catalog is not ready, but honours an explicit choice", () => {
    expect(resolveLanguage("", ["fr-CA", "de"])).toBe("en");
    expect(resolveLanguage("fr", ["en"])).toBe("fr");
  });
  it("sets lang and dir on <html>, and falls back to en per key for empty catalogs", async () => {
    const g = globalThis as unknown as { document?: unknown };
    g.document = { documentElement: { lang: "", dir: "" } }; // vitest runs without a DOM
    const document = g.document as { documentElement: { lang: string; dir: string } };
    await setLanguage("ar");
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
    expect(t("nav.phone")).toBe(arCore["nav.phone"]); // the Arabic catalog is loaded
    expect(t("nav.phone")).not.toBe("Phone");
    await setLanguage("de");
    expect(document.documentElement.dir).toBe("ltr");
    await setLanguage("en");
    delete g.document;
  });
  it("always formats numbers with Latin digits, also in Arabic", () => {
    expect(intlLocale("ar")).toBe("ar-u-nu-latn");
    expect(new Intl.NumberFormat(intlLocale("ar")).format(1234)).toBe("1,234");
    expect(formatMessage("{n, plural, other {# x}}", { n: 12 }, "ar")).toBe("12 x");
    expect(formatLocale()).toBe("en");
  });
});
