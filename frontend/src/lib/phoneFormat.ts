/**
 * Dialer number display (#22) and pre-dial sanity checks (#35). A small in-repo region table instead of libphonenumber.
 *
 * The field SHOWS a formatted number but the dialled value stays raw: formatting only ever inserts " ", "(", ")" and
 * "-", so the raw characters keep their order and `rawCountBefore` / `displayPosAfter` map a caret between the two.
 * Anything that is not a plain phone number (letters, "@", "*" or "#" feature codes) is shown untouched, and so is
 * a short extension: national formats only start once the number is long enough to be an outside number.
 */
import { splitPostDial } from "../phone/dtmf";

export type Family = "nanp" | "uk" | "de" | "fr" | "au" | "jp" | "generic";

const COUNTRY_FAMILY: Record<string, Family> = {
  US: "nanp", CA: "nanp", GB: "uk", IE: "uk", DE: "de", AT: "de", FR: "fr", AU: "au", NZ: "au", JP: "jp",
};

/** Which national format to use: the ring region (the account's "where am I" setting) first, then the UI locale. */
export function familyFor(ringRegion: string, locale: string): Family {
  const country = (locale.split(/[-_]/)[1] ?? "").toUpperCase();
  const byLocale = COUNTRY_FAMILY[country] ?? "generic";
  switch (ringRegion) {
    case "na": return "nanp";
    case "uk": return "uk";
    case "au": return "au";
    case "jp": return "jp";
    case "eu": return byLocale === "de" || byLocale === "fr" ? byLocale : "generic";
    default: return byLocale;
  }
}

/** Calling codes we format by hand; every other code gets the generic E.164 grouping. */
const CC_FAMILY: Record<string, Family> = { "1": "nanp", "44": "uk", "49": "de", "33": "fr", "61": "au", "81": "jp" };

/** Length of the country calling code that starts `digits` (digits after "+"). Approximate for the rare 3-digit codes. */
export function ccLength(digits: string): number {
  const d1 = digits[0] ?? "";
  const d2 = digits.slice(0, 2);
  if (d1 === "1" || d1 === "7") return 1;
  if (d1 === "2") return d2 === "20" || d2 === "27" ? 2 : 3;
  if (d1 === "3") return d2 === "35" || d2 === "37" || d2 === "38" ? 3 : 2;
  if (d1 === "4") return d2 === "42" ? 3 : 2;
  if (d1 === "5") return d2 === "50" || d2 === "59" ? 3 : 2;
  if (d1 === "6") return d2 === "67" || d2 === "68" || d2 === "69" ? 3 : 2;
  if (d1 === "8") return ["85", "88"].includes(d2) ? 3 : 2;
  if (d1 === "9") return ["96", "97", "99"].includes(d2) ? 3 : 2;
  return 2;
}

/** Split `s` into chunks of the given sizes; the last size may be exceeded by the remainder. */
function chunks(s: string, sizes: number[], sep = " "): string {
  const out: string[] = [];
  let i = 0;
  for (let k = 0; k < sizes.length && i < s.length; k++) {
    const last = k === sizes.length - 1;
    out.push(last ? s.slice(i) : s.slice(i, i + sizes[k]!));
    i += sizes[k]!;
  }
  return out.join(sep);
}

/** Generic E.164 grouping of the digits after the calling code: groups of 3, a lone trailing digit joins the last. */
function generic(rest: string): string {
  const g = rest.match(/.{1,3}/g) ?? [];
  if (g.length > 1 && g[g.length - 1]!.length === 1) g.splice(-2, 2, g[g.length - 2]! + g[g.length - 1]!);
  return g.join(" ");
}

/** North American 10 digits, progressive: "555-1234", "(555) 123-4", "(555) 123-4567". */
function nanp(d: string): string {
  if (d.length < 7) return d;
  if (d.length === 7) return `${d.slice(0, 3)}-${d.slice(3)}`;
  return `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}`;
}

function nationalIntl(family: Family, rest: string): string {
  switch (family) {
    case "nanp": {
      if (rest.length < 4) return rest;
      return rest.length <= 6 ? `(${rest.slice(0, 3)}) ${rest.slice(3)}` : `(${rest.slice(0, 3)}) ${rest.slice(3, 6)}-${rest.slice(6)}`;
    }
    case "uk": return rest[0] === "2" ? chunks(rest, [2, 4, 4]) : chunks(rest, [4, 6]);
    case "de": return chunks(rest, [3, 8]);
    case "fr": return chunks(rest, [1, 2, 2, 2, 2]);
    case "au": return rest[0] === "4" ? chunks(rest, [3, 3, 3]) : chunks(rest, [1, 4, 4]);
    case "jp": return rest[0] === "3" || rest[0] === "6" ? chunks(rest, [1, 4, 4]) : chunks(rest, [2, 4, 4]);
    default: return generic(rest);
  }
}

/** A national number written with its trunk "0" (UK, DE, FR, AU, JP); other regions return null. */
function nationalTrunk(family: Family, d: string): string | null {
  if (d.length < 5 || d[0] !== "0" || d[1] === "0") return null; // "00…" is the international prefix
  switch (family) {
    case "uk": return d[1] === "2" ? chunks(d, [3, 4, 4]) : chunks(d, [5, 6]);
    case "de": return /^01[567]/.test(d) ? chunks(d, [4, 8]) : chunks(d, [3, 8]);
    case "fr": return chunks(d, [2, 2, 2, 2, 2]);
    case "au": return d[1] === "4" ? chunks(d, [4, 3, 3]) : chunks(d, [2, 4, 4]);
    case "jp": return /^0[3-6]/.test(d) ? chunks(d, [2, 4, 4], "-") : /^0[789]0/.test(d) ? chunks(d, [3, 4, 4], "-") : chunks(d, [3, 3, 4], "-");
    default: return null;
  }
}

/** The number part (no ",;" tones) formatted for display. Never throws; unknown shapes come back unchanged. */
function formatMain(raw: string, family: Family): string {
  if (!/^\+?[0-9]+$/.test(raw)) return raw; // letters, "@", "*", "#": a code or an address, show as typed
  if (raw[0] === "+") {
    const d = raw.slice(1);
    if (!d) return raw;
    const n = ccLength(d);
    const cc = d.slice(0, n);
    const rest = d.slice(n);
    if (!rest) return `+${cc}`;
    return `+${cc} ${nationalIntl(CC_FAMILY[cc] ?? "generic", rest)}`;
  }
  if (family === "nanp") {
    if (raw.length === 11 && raw[0] === "1") return `1 ${nanp(raw.slice(1))}`;
    return raw.length >= 7 ? nanp(raw) : raw;
  }
  return nationalTrunk(family, raw) ?? raw;
}

/** Display form of the field value. "602,4242#" keeps its post-dial tones as typed. */
export function formatNumber(raw: string, family: Family): string {
  const { number, postDial } = splitPostDial(raw);
  return formatMain(number, family) + postDial;
}

const SEPARATORS = /[\s()-]/g;

/** Back from the display string to the raw value: separators are never part of it. */
export function toRaw(display: string): string {
  return display.replace(SEPARATORS, "");
}

/** How many raw characters lie before display position `pos`. */
export function rawCountBefore(display: string, pos: number): number {
  return toRaw(display.slice(0, pos)).length;
}

/** The display position just after the `n`-th raw character (0 → 0, past the end → the end). */
export function displayPosAfter(display: string, n: number): number {
  if (n <= 0) return 0;
  let seen = 0;
  for (let i = 0; i < display.length; i++) {
    if (!/[\s()-]/.test(display[i]!)) seen++;
    if (seen === n) return i + 1;
  }
  return display.length;
}

/** Characters the text keyboard may enter: the number charset, post-dial "," ";", and "@ . _ -" for addresses. */
export const TEXT_CHARSET = /[^0-9A-Za-z+*#,;@._-]/g;
export const cleanTyped = (s: string, text: boolean) => (text ? s.replace(TEXT_CHARSET, "") : toRaw(s));

/** Is this clipboard text worth offering as a number to dial (#32)? */
export function looksLikeNumber(text: string): boolean {
  const s = text.trim().replace(/^(tel|sip):/i, "");
  if (s.length < 3 || s.length > 64) return false;
  if (/^[A-Za-z0-9._-]+@[A-Za-z0-9.-]+$/.test(s)) return true;
  return /^\+?[0-9][0-9\s().\-*#]*$/.test(s) && (s.match(/[0-9]/g) ?? []).length >= 3;
}

// ---- sanity (#35) ------------------------------------------------------------------------------------------

export type Warning = { code: "doubledCc" | "tooShort" | "doubleZero"; fixed?: string };

/** Shortest plausible national number length (digits after the calling code) per country. */
const MIN_NATIONAL: Record<string, number> = { "1": 10, "44": 9, "49": 6, "33": 9, "61": 9, "81": 9 };

/**
 * Things that are almost certainly a typo for the number to ring (not the post-dial tones). Returns a list (usually
 * empty). `fixed` is a corrected number when there is an obvious one. Short extensions, feature codes and addresses
 * never warn.
 */
export function sanityWarnings(input: string, family: Family): Warning[] {
  const n = splitPostDial(input).number;
  if (!/^\+?[0-9]+$/.test(n) && !/^00\+/.test(n)) return [];
  const out: Warning[] = [];
  if (/^00\+/.test(n)) {
    out.push({ code: "doubleZero", fixed: n.slice(2) });
    return out;
  }
  if (n[0] === "+") {
    const d = n.slice(1);
    const cc = d.slice(0, ccLength(d));
    if (d.length > cc.length && d.startsWith(cc + cc) && cc in CC_FAMILY) {
      out.push({ code: "doubledCc", fixed: "+" + d.slice(cc.length) });
    }
    const min = MIN_NATIONAL[cc];
    if (min !== undefined && d.length > cc.length && d.length - cc.length < min && !out.length) out.push({ code: "tooShort" });
    return out;
  }
  if (family === "nanp") {
    // 7 digits is a local number and shorter ones are extensions; 8-9 digits (or "1" + 7-9) match neither
    const len = n[0] === "1" ? n.length - 1 : n.length;
    if (len >= 8 && len <= 9) out.push({ code: "tooShort" });
  } else if (family !== "generic" && n[0] === "0" && n[1] !== "0" && n.length >= 5 && n.length < 9 && family !== "de") {
    out.push({ code: "tooShort" });
  }
  return out;
}

/** Does a call from `remote` match the notified `caller`? Undefined caller = no restriction. Compared as dialled digits. */
export function callerMatches(caller: string | undefined, remote: string | undefined): boolean {
  if (caller === undefined) return true;
  const norm = (n: string | undefined) => (n ?? "").replace(/[^0-9+*#]/g, "");
  return norm(caller) === norm(remote);
}
