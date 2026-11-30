import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { ACCENTS, contrastRatio, DEFAULTS, htmlState, luminance, parseAppearance } from "./theme";

const css = readFileSync(new URL("../index.css", import.meta.url), "utf8");

/** Colour tokens of the first rule whose selector is exactly `selector` (rules are written `selector { ... }`). */
function block(selector: string): Record<string, string> {
  const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const m = new RegExp(`^${esc} \\{([^}]*)\\}`, "m").exec(css);
  if (!m) throw new Error(`no rule: ${selector}`);
  const out: Record<string, string> = {};
  for (const d of m[1]!.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{3,6})/g)) out[d[1]!] = d[2]!;
  return out;
}

describe("contrast maths", () => {
  it("matches WCAG reference values", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(contrastRatio("#ffffff", "#ffffff")).toBeCloseTo(1, 5);
    expect(contrastRatio("#767676", "#ffffff")).toBeGreaterThan(4.5); // the classic AA grey
    expect(contrastRatio("#777777", "#ffffff")).toBeLessThan(4.5);
    expect(luminance("#fff")).toBeCloseTo(1, 5);
  });
});

describe("accent tokens", () => {
  for (const id of ACCENTS) {
    it(`${id}: accent-fg >= 4.5:1 on accent, light and dark`, () => {
      const light = block(`:root[data-accent="${id}"]`);
      const dark = block(`.dark[data-accent="${id}"]`);
      expect(contrastRatio(light.accent!, light["accent-fg"]!)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(dark.accent!, dark["accent-fg"]!)).toBeGreaterThanOrEqual(4.5);
    });
    it(`${id}: accent as text is readable on its surface`, () => {
      expect(contrastRatio(block(`:root[data-accent="${id}"]`).accent!, block(":root").surface!)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(block(`.dark[data-accent="${id}"]`).accent!, block(".dark").surface!)).toBeGreaterThanOrEqual(4.5);
    });
  }
  it("the :root / .dark default equals the sky set", () => {
    expect(block(":root").accent).toBe(block(':root[data-accent="sky"]').accent);
    expect(block(".dark").accent).toBe(block('.dark[data-accent="sky"]').accent);
  });
});

describe("AMOLED and high contrast", () => {
  it("AMOLED surfaces are pure black", () => {
    const b = block(".dark[data-amoled]");
    expect(b.surface).toBe("#000000");
    expect(b.bg).toBe("#000000");
  });
  for (const sel of [':root[data-contrast="high"]', '.dark[data-contrast="high"]']) {
    it(`${sel}: text, muted and status colours reach AAA (7:1) on bg and surface-2`, () => {
      const b = block(sel);
      for (const bg of [b.bg!, b.surface!, b["surface-2"]!]) {
        for (const fg of ["text", "muted", "ok", "warn", "danger", "accent"]) {
          expect(contrastRatio(b[fg]!, bg), `${fg} on ${bg}`).toBeGreaterThanOrEqual(7);
        }
      }
      expect(contrastRatio(b.accent!, b["accent-fg"]!)).toBeGreaterThanOrEqual(7);
    });
  }
});

describe("token selection", () => {
  it("falls back to defaults for junk", () => {
    expect(parseAppearance({ mode: "neon", accent: "pink", contrast: "x", density: "tiny" })).toEqual(DEFAULTS);
  });
  it("reads every valid value", () => {
    expect(parseAppearance({ mode: "amoled", accent: "violet", contrast: "high", density: "compact" })).toEqual({
      mode: "amoled",
      accent: "violet",
      highContrast: true,
      density: "compact",
    });
  });
  it("amoled and dark are dark; system follows the OS", () => {
    const a = { ...DEFAULTS };
    expect(htmlState({ ...a, mode: "amoled" }, false)).toMatchObject({ dark: true, amoled: true });
    expect(htmlState({ ...a, mode: "dark" }, false)).toMatchObject({ dark: true, amoled: false });
    expect(htmlState({ ...a, mode: "light" }, true).dark).toBe(false);
    expect(htmlState({ ...a, mode: "system" }, true).dark).toBe(true);
    expect(htmlState({ ...a, mode: "system" }, false).dark).toBe(false);
  });
  it("carries accent, contrast and density through", () => {
    expect(htmlState({ mode: "light", accent: "rose", highContrast: true, density: "compact" }, false)).toEqual({
      dark: false,
      amoled: false,
      accent: "rose",
      contrast: "high",
      density: "compact",
    });
  });
});
