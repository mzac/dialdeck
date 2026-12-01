/**
 * Appearance: theme mode, accent colour, high contrast and density. Stored per device in localStorage (keys in KEYS);
 * settings sync (P1) may sync these same keys.
 *
 * `applyAppearance()` writes the result onto <html> as a class and data attributes; index.css maps them to tokens:
 *   .dark                      dark palette (mode "dark", "amoled", or "system" with a dark OS)
 *   data-amoled="1"            pure black surfaces (only with .dark)
 *   data-accent="<id>"         one of ACCENTS (token set for light and dark in index.css)
 *   data-contrast="high"       AAA text, 2 px focus rings, borders on every control
 *   data-density="compact"     smaller row heights (--row-h, --tap)
 * The accent token values live in index.css; lib/theme.test.ts parses that file and checks every pair for contrast.
 */
import { useSyncExternalStore } from "react";

export type ThemeMode = "system" | "light" | "dark" | "amoled";
export type Density = "comfortable" | "compact";
export const ACCENTS = ["sky", "violet", "emerald", "rose", "amber", "slate"] as const;
export type Accent = (typeof ACCENTS)[number];

export type Appearance = { mode: ThemeMode; accent: Accent; highContrast: boolean; density: Density };

/** Swatch colours for the picker (the light-palette accent). */
export const ACCENT_SWATCH: Record<Accent, string> = {
  sky: "#0369a1",
  violet: "#6d28d9",
  emerald: "#047857",
  rose: "#be123c",
  amber: "#b45309",
  slate: "#475569",
};

export const KEYS = {
  mode: "dialdeck.theme", // same key the old Auto/Light/Dark picker used
  accent: "dialdeck.accent",
  contrast: "dialdeck.contrast",
  density: "dialdeck.density",
} as const;

export const DEFAULTS: Appearance = { mode: "system", accent: "sky", highContrast: false, density: "comfortable" };

const get = (k: string): string | null => {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
};
const set = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* private mode */
  }
};

const MODES: ThemeMode[] = ["system", "light", "dark", "amoled"];

/** Pure: turn raw stored strings into a valid Appearance (unknown values fall back to the defaults). */
export function parseAppearance(raw: { mode?: string | null; accent?: string | null; contrast?: string | null; density?: string | null }): Appearance {
  return {
    mode: MODES.includes(raw.mode as ThemeMode) ? (raw.mode as ThemeMode) : DEFAULTS.mode,
    accent: (ACCENTS as readonly string[]).includes(raw.accent ?? "") ? (raw.accent as Accent) : DEFAULTS.accent,
    highContrast: raw.contrast === "high",
    density: raw.density === "compact" ? "compact" : "comfortable",
  };
}

export function readAppearance(): Appearance {
  return parseAppearance({ mode: get(KEYS.mode), accent: get(KEYS.accent), contrast: get(KEYS.contrast), density: get(KEYS.density) });
}

/** Pure: the attributes <html> gets for an Appearance. `osDark` is the prefers-color-scheme result. */
export function htmlState(a: Appearance, osDark: boolean) {
  const dark = a.mode === "dark" || a.mode === "amoled" || (a.mode === "system" && osDark);
  return {
    dark,
    amoled: a.mode === "amoled",
    accent: a.accent,
    contrast: a.highContrast ? "high" : "normal",
    density: a.density,
  };
}

const prefersDark = () => {
  try {
    return matchMedia("(prefers-color-scheme: dark)").matches;
  } catch {
    return false;
  }
};

let current: Appearance = readAppearance();
const listeners = new Set<() => void>();

/** Apply the stored (or given) appearance to <html>. Safe to call repeatedly. */
export function applyAppearance(a: Appearance = readAppearance()) {
  current = a;
  const s = htmlState(a, prefersDark());
  const el = document.documentElement;
  el.classList.toggle("dark", s.dark);
  el.dataset.accent = s.accent;
  el.dataset.contrast = s.contrast;
  el.dataset.density = s.density;
  if (s.amoled) el.dataset.amoled = "1";
  else delete el.dataset.amoled;
  listeners.forEach((l) => l());
}

/** Change one or more fields, persist them and apply. */
export function setAppearance(patch: Partial<Appearance>) {
  const a = { ...current, ...patch };
  if (patch.mode !== undefined) set(KEYS.mode, a.mode);
  if (patch.accent !== undefined) set(KEYS.accent, a.accent);
  if (patch.highContrast !== undefined) set(KEYS.contrast, a.highContrast ? "high" : "normal");
  if (patch.density !== undefined) set(KEYS.density, a.density);
  applyAppearance(a);
}

/** Re-apply when the OS light/dark preference flips (only matters in "system" mode). */
export function watchSystemTheme(): () => void {
  try {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const on = () => applyAppearance(readAppearance());
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  } catch {
    return () => {};
  }
}

export function useAppearance(): Appearance {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => current,
  );
}

// ---- contrast maths (WCAG 2.x) ---------------------------------------------------------------------------------

export function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  const f = h.length === 3 ? [...h].map((c) => c + c).join("") : h;
  return [parseInt(f.slice(0, 2), 16), parseInt(f.slice(2, 4), 16), parseInt(f.slice(4, 6), 16)];
}

export function luminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}
