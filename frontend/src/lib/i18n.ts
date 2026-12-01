/**
 * Tiny i18n core (no dependency).
 *
 * - Dictionaries are flat JSON files `src/i18n/<lang>/<namespace>.json` (`"ns.key": "message"`). `en` is bundled and is
 *   the source of truth; every other language is its own lazy chunk. A missing key falls back to `en`.
 * - Messages use ICU-lite: `{name}`, `{n, plural, =0 {none} one {# item} other {# items}}` (categories from
 *   `Intl.PluralRules`, `#` is the number) and `{kind, select, a {..} other {..}}`.
 * - `t(key, {name})` works anywhere; components call `useT()` so they re-render when the language changes.
 *   `tRich` accepts React nodes as params (e.g. `<b>`).
 * - Language resolution: the user's saved pref (server, cached in localStorage) -> `navigator.languages` -> `en`.
 * - `en-XA` is a pseudo locale: accented, ~30 % longer, and right-to-left, so unextracted strings, overflow and RTL
 *   layout bugs show up without a real RTL translation.
 *
 * Adding a namespace: create `src/i18n/en/<ns>.json` (and the other languages), then widen `MessageKey` below.
 */
import { createElement, Fragment, type ReactNode, useSyncExternalStore } from "react";
import { api } from "../api";
import core from "../i18n/en/core.json";
import dialer from "../i18n/en/dialer.json";
import directory from "../i18n/en/directory.json";
import incoming from "../i18n/en/incoming.json";
import intercom from "../i18n/en/intercom.json";
import incall from "../i18n/en/incall.json";
import paging from "../i18n/en/paging.json";
import type features from "../i18n/en/features.json";
import history from "../i18n/en/history.json";
import type about from "../i18n/en/about.json";
import type help from "../i18n/en/help.json";
import type diag from "../i18n/en/diag.json";
import type appearance from "../i18n/en/appearance.json";
import type motion from "../i18n/en/motion.json";
import type onboarding from "../i18n/en/onboarding.json";
import type account from "../i18n/en/account.json";
import type shares from "../i18n/en/shares.json";
import type adminboard from "../i18n/en/adminboard.json";
import type modes from "../i18n/en/modes.json";
import type errors from "../i18n/en/errors.json";
import type shell from "../i18n/en/shell.json";
import type callNs from "../i18n/en/call.json";
import type recents from "../i18n/en/recents.json";
import type contacts from "../i18n/en/contacts.json";
import type settingsNs from "../i18n/en/settings.json";
import type adminNs from "../i18n/en/admin.json";
import type authNs from "../i18n/en/auth.json";

export type MessageKey =
  | keyof typeof core
  | keyof typeof dialer
  | keyof typeof directory
  | keyof typeof incoming
  | keyof typeof intercom
  | keyof typeof paging
  | keyof typeof incall
  | keyof typeof features
  | keyof typeof history
  | keyof typeof about
  | keyof typeof help
  | keyof typeof diag
  | keyof typeof appearance
  | keyof typeof motion
  | keyof typeof onboarding
  | keyof typeof account
  | keyof typeof shares
  | keyof typeof adminboard
  | keyof typeof modes
  | keyof typeof errors
  | keyof typeof shell
  | keyof typeof callNs
  | keyof typeof recents
  | keyof typeof contacts
  | keyof typeof settingsNs
  | keyof typeof adminNs
  | keyof typeof authNs;

export type Params = Record<string, string | number>;
export type RichParams = Record<string, string | number | ReactNode>;

export const PSEUDO = "en-XA";
const RTL_BASE = new Set(["ar", "he", "fa", "ur"]);
/** Supported languages in picker order, with their own names. Every one except `en` is beta until a native review. */
const NAMES: Record<string, string> = {
  en: "English",
  fr: "Français",
  es: "Español",
  de: "Deutsch",
  "pt-BR": "Português (Brasil)",
  ar: "العربية",
  [PSEUDO]: "Pseudo (RTL test)",
};
const BETA = new Set(["fr", "es", "de", "pt-BR", "ar"]);
const STORE_KEY = "dd.lang";

type Dict = Record<string, string>;

const enModules = import.meta.glob<Dict>("../i18n/en/*.json", { eager: true, import: "default" });
const EN: Dict = Object.assign({}, ...Object.values(enModules));
// Every other language is lazy: one chunk per file.
const lazyModules = import.meta.glob<Dict>(["../i18n/*/*.json", "!../i18n/en/*.json"], { import: "default" });

/**
 * Languages offered in the picker: English, every supported language that has a catalog directory, and the pseudo
 * locale. `name` is a getter so the "(beta)" marker is translated at render time; `beta` is there for custom pickers.
 */
export type LanguageOption = { code: string; name: string; beta: boolean };
/** The pseudo locale is a developer tool: offered in dev builds, or when the page was opened with `?pseudo` (the flag
 *  then lasts for the tab session, which is how tools/e2e_i18n.py reaches it). */
function pseudoOffered(): boolean {
  if (import.meta.env.DEV) return true;
  try {
    if (new URLSearchParams(location.search).has("pseudo")) sessionStorage.setItem("dialdeck.pseudo", "1");
    return sessionStorage.getItem("dialdeck.pseudo") === "1";
  } catch {
    return false;
  }
}
export const LANGUAGES: LanguageOption[] = (() => {
  const dirs = new Set<string>(pseudoOffered() ? ["en", PSEUDO] : ["en"]);
  for (const path of Object.keys(lazyModules)) dirs.add(path.split("/")[2]!);
  const order = Object.keys(NAMES);
  const codes = [...dirs].sort((a, b) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99));
  return codes.map((code) => {
    const beta = BETA.has(code);
    const base = NAMES[code] ?? displayName(code);
    return {
      code,
      beta,
      get name() {
        return beta ? `${base} (${t("lang.beta")})` : base;
      },
    };
  });
})();

function displayName(code: string): string {
  try {
    return new Intl.DisplayNames([code], { type: "language" }).of(code) ?? code;
  } catch {
    return code;
  }
}

export const isRtl = (code: string): boolean => code === PSEUDO || RTL_BASE.has(code.split("-")[0]!);

// ---- state ----------------------------------------------------------------------------------------------------

export type FormatPrefs = { hourCycle: "" | "h12" | "h23"; weekStart: number }; // weekStart -1 = automatic
let locale = "en";
let messages: Dict = EN;
let pref = "";
let fmtPrefs: FormatPrefs = { hourCycle: "", weekStart: -1 };
let version = 0;
const listeners = new Set<() => void>();
const cache = new Map<string, Dict>([["en", EN]]);

function notify() {
  version++;
  listeners.forEach((l) => l());
}
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};

/** The active language code (`en`, `fr`, `en-XA`...). */
export const getLanguage = () => locale;
/** The saved preference: "" means follow the browser. */
export const getLanguagePref = () => pref;
export const getFormatPrefs = () => fmtPrefs;

/**
 * Locale handed to `Intl` for `lang`. Decision: digits are always Latin (0-9), including in Arabic (`-u-nu-latn`):
 * phone numbers, extensions and dial strings are dialled with Latin digits, and mixing numeral systems in one screen
 * (a duration beside a number) is confusing. Month/day names, plural rules and date order still follow the language.
 * The pseudo locale formats like Arabic so format changes are visible.
 */
export function intlLocale(lang: string): string {
  if (lang === PSEUDO) return "ar-u-nu-latn";
  return lang.split("-")[0] === "ar" && !/-u-/.test(lang) ? `${lang}-u-nu-latn` : lang;
}

/** Locale handed to `Intl` for the active language (see `intlLocale`). */
export function formatLocale(): string {
  return intlLocale(locale);
}

export function setFormatPrefs(p: Partial<FormatPrefs>) {
  fmtPrefs = { ...fmtPrefs, ...p };
  notify();
}

/**
 * Languages whose catalog is complete enough to be chosen AUTOMATICALLY from the browser's language list. A beta
 * language with an empty or partial catalog is only used when the user picks it in Settings, so nobody gets a
 * half-English UI by default. The translation batch flips a language on by adding its code here (e.g. "fr").
 */
export const AUTO_LOCALES = new Set<string>([]);

/** Pick the best supported language: exact match, then same base language, else `en`. */
export function resolveLanguage(preference: string, browser: readonly string[] = typeof navigator === "undefined" ? [] : (navigator.languages ?? [navigator.language])): string {
  const have = LANGUAGES.map((l) => l.code);
  const lower = new Map(have.map((c) => [c.toLowerCase(), c]));
  for (const want of preference ? [preference] : browser) {
    const w = want.toLowerCase();
    const base = w.split("-")[0]!;
    const hit = lower.get(w) ?? lower.get(base) ?? have.find((c) => c.toLowerCase().split("-")[0] === base && c !== PSEUDO);
    if (hit && (preference || (hit !== PSEUDO && (hit === "en" || AUTO_LOCALES.has(hit))))) return hit;
  }
  return "en";
}

async function load(code: string): Promise<Dict> {
  const hit = cache.get(code);
  if (hit) return hit;
  if (code === PSEUDO) return EN;
  const parts = await Promise.all(Object.entries(lazyModules).filter(([p]) => p.split("/")[2] === code).map(([, m]) => m()));
  const dict: Dict = Object.assign({}, ...parts);
  cache.set(code, dict);
  return dict;
}

function applyDocument() {
  if (typeof document === "undefined") return;
  const el = document.documentElement;
  el.lang = locale;
  el.dir = isRtl(locale) ? "rtl" : "ltr";
}

/** Set the language ("" = automatic). Loads the dictionary, updates `<html lang dir>` and re-renders subscribers. */
export async function setLanguage(preference: string): Promise<void> {
  pref = preference;
  try {
    if (preference) localStorage.setItem(STORE_KEY, preference);
    else localStorage.removeItem(STORE_KEY);
  } catch {
    /* private mode: the server copy still applies after sign-in */
  }
  const code = resolveLanguage(preference);
  try {
    messages = await load(code);
    locale = code;
  } catch {
    messages = EN; // chunk failed to load (offline): stay readable
    locale = "en";
  }
  applyDocument();
  notify();
}

/** Call once at start-up: applies the cached preference (or the browser language) before the first render. */
export function initI18n(): Promise<void> {
  let cached = "";
  try {
    cached = localStorage.getItem(STORE_KEY) ?? "";
  } catch {
    /* ignore */
  }
  return setLanguage(cached);
}

type ServerPrefs = { language?: string | null; hour_cycle?: string | null; week_start?: number | null };

/** After sign-in: apply the language and format prefs saved on the server (they follow the user across devices). */
export async function syncLocaleFromServer(): Promise<void> {
  const p = await api.get<ServerPrefs>("/api/me/prefs").catch(() => null);
  if (!p) return;
  fmtPrefs = { hourCycle: (p.hour_cycle as FormatPrefs["hourCycle"]) || "", weekStart: p.week_start ?? -1 };
  await setLanguage(p.language ?? "");
}

/** Save language/format prefs on the server and apply them. Only the fields given change. */
export async function saveLocalePrefs(patch: { language?: string; hourCycle?: FormatPrefs["hourCycle"]; weekStart?: number }): Promise<void> {
  await api.put("/api/me/prefs", {
    ...(patch.language !== undefined && { language: patch.language }),
    ...(patch.hourCycle !== undefined && { hour_cycle: patch.hourCycle }),
    ...(patch.weekStart !== undefined && { week_start: patch.weekStart }),
  });
  if (patch.hourCycle !== undefined || patch.weekStart !== undefined)
    setFormatPrefs({ ...(patch.hourCycle !== undefined && { hourCycle: patch.hourCycle }), ...(patch.weekStart !== undefined && { weekStart: patch.weekStart }) });
  if (patch.language !== undefined) await setLanguage(patch.language);
}

// ---- message formatting ---------------------------------------------------------------------------------------

const ACCENTS: Record<string, string> = {
  a: "á", b: "ƀ", c: "ç", d: "ð", e: "é", f: "ƒ", g: "ĝ", h: "ĥ", i: "í", j: "ĵ", k: "ķ", l: "ļ", m: "ɱ", n: "ñ",
  o: "ö", p: "þ", q: "ƣ", r: "ŕ", s: "š", t: "ţ", u: "û", v: "ṽ", w: "ŵ", x: "ẋ", y: "ý", z: "ž",
  A: "Á", B: "Ɓ", C: "Ç", D: "Ð", E: "É", F: "Ƒ", G: "Ĝ", H: "Ĥ", I: "Í", J: "Ĵ", K: "Ķ", L: "Ļ", M: "Ṁ", N: "Ñ",
  O: "Ö", P: "Þ", Q: "Ƣ", R: "Ŕ", S: "Š", T: "Ţ", U: "Û", V: "Ṽ", W: "Ŵ", X: "Ẋ", Y: "Ý", Z: "Ž",
};
const accent = (s: string) => s.replace(/[A-Za-z]/g, (c) => ACCENTS[c]!);

function matchBrace(s: string, open: number): number {
  let depth = 0;
  for (let i = open; i < s.length; i++) {
    if (s[i] === "{") depth++;
    else if (s[i] === "}" && --depth === 0) return i;
  }
  return -1;
}

/** Parse `sel {text} sel {text}` into [selector, text] pairs. */
function branches(s: string): [string, string][] {
  const out: [string, string][] = [];
  let i = 0;
  while (i < s.length) {
    const open = s.indexOf("{", i);
    if (open < 0) break;
    const close = matchBrace(s, open);
    if (close < 0) break;
    out.push([s.slice(i, open).trim(), s.slice(open + 1, close)]);
    i = close + 1;
  }
  return out;
}

/** Format an ICU-lite message. `lit` post-processes literal text only (used by the pseudo locale). */
export function formatMessage(msg: string, params: Params = {}, lang = "en", lit: (s: string) => string = (s) => s, hash?: string): string {
  let out = "";
  let i = 0;
  while (i < msg.length) {
    const open = msg.indexOf("{", i);
    if (open < 0) break;
    const close = matchBrace(msg, open);
    if (close < 0) break;
    const text = msg.slice(i, open);
    out += lit(hash === undefined ? text : text.replaceAll("#", hash));
    const inner = msg.slice(open + 1, close);
    const c1 = inner.indexOf(",");
    if (c1 < 0) {
      const v = params[inner.trim()];
      out += v === undefined ? `{${inner}}` : String(v);
    } else {
      const name = inner.slice(0, c1).trim();
      const rest = inner.slice(c1 + 1);
      const c2 = rest.indexOf(",");
      const kind = (c2 < 0 ? rest : rest.slice(0, c2)).trim();
      const opts = branches(c2 < 0 ? "" : rest.slice(c2 + 1));
      const v = params[name];
      let pick: string | undefined;
      let h: string | undefined;
      if (kind === "plural") {
        const n = Number(v);
        h = new Intl.NumberFormat(intlLocale(lang)).format(n);
        // Categories: zero/one/two/few/many/other (Arabic uses all six); an exact `=n` always wins.
        pick = (opts.find(([s]) => s === `=${n}`) ?? opts.find(([s]) => s === new Intl.PluralRules(intlLocale(lang)).select(n)) ?? opts.find(([s]) => s === "other"))?.[1];
      } else if (kind === "select") {
        pick = (opts.find(([s]) => s === String(v)) ?? opts.find(([s]) => s === "other"))?.[1];
      }
      if (pick !== undefined) out += formatMessage(pick, params, lang, lit, h);
    }
    i = close + 1;
  }
  const tail = msg.slice(i);
  return out + lit(hash === undefined ? tail : tail.replaceAll("#", hash));
}

const warned = new Set<string>();
function lookup(key: string): string {
  const m = messages[key] ?? EN[key];
  if (m === undefined) {
    if (import.meta.env.DEV && !warned.has(key)) {
      warned.add(key);
      console.warn(`[i18n] missing key: ${key}`);
    }
    return key;
  }
  if (messages[key] === undefined && locale !== "en" && locale !== PSEUDO && import.meta.env.DEV && !warned.has(key)) {
    warned.add(key);
    console.warn(`[i18n] ${locale} is missing ${key}, using English`);
  }
  return m;
}

/** Translate a key. Safe outside React; inside components prefer `useT()` so the view updates on language change. */
export function t(key: MessageKey, params?: Params): string {
  const msg = lookup(key);
  if (locale !== PSEUDO) return formatMessage(msg, params, locale);
  const out = formatMessage(msg, params, "en", accent);
  return `${out}${"·".repeat(Math.ceil(out.length * 0.3))}`; // ~30 % longer
}

/** Like `t`, but params may be React nodes (`{user}` -> `<b>alice</b>`). Returns a node. */
export function tRich(key: MessageKey, params: RichParams): ReactNode {
  const nodes: Record<string, ReactNode> = {};
  const plain: Params = {};
  for (const [k, v] of Object.entries(params)) {
    if (typeof v === "string") plain[k] = v.replaceAll("\u0000", "");
    else if (typeof v === "number") plain[k] = v;
    else {
      nodes[k] = v;
      plain[k] = `\u0000${k}\u0000`;
    }
  }
  const parts = t(key, plain).split("\u0000");
  return createElement(Fragment, null, ...parts.map((p, i) => (i % 2 ? createElement(Fragment, { key: i }, nodes[p]) : p)));
}

/** Subscribe a component to language/format changes. Returns a counter that changes on every update. */
export function useLocale(): number {
  return useSyncExternalStore(subscribe, () => version);
}

/** `const t = useT()` in a component: re-renders on language change. */
export function useT(): typeof t {
  useLocale();
  return t;
}
