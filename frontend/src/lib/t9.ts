// T9 matching for the dialer: digits typed on the keypad find contacts whose NAME could be spelled with them,
// or whose NUMBER contains them. Pure functions; the per-contact keys are computed once per contacts array.
//
// Examples (keypad 2=abc 3=def 4=ghi 5=jkl 6=mno 7=pqrs 8=tuv 9=wxyz):
//   t9("Echo")                      -> "3246"
//   "52"   matches "Jane Bloggs"    (initials J=5, B=2)
//   "25"   matches "Alice Demo"     (first word starts A=2, L=5)
//   "3246" matches "Echo Tester"    (E-C-H-O)
//   "100"  matches number 1001      (substring; needs >= 3 digits)
import type { Contact } from "./contactsStore";

const KEYS: Record<string, string> = {};
["abc", "def", "ghi", "jkl", "mno", "pqrs", "tuv", "wxyz"].forEach((letters, i) => {
  for (const ch of letters) KEYS[ch] = String(i + 2);
});

/** Keypad digits for a string; accented letters are folded, anything else (spaces, punctuation) is dropped. */
export function t9(s: string): string {
  let out = "";
  for (const ch of s.normalize("NFD").toLowerCase()) {
    const k = KEYS[ch];
    if (k) out += k;
    else if (ch >= "0" && ch <= "9") out += ch;
  }
  return out;
}

export type NameKeys = { words: string[]; initials: string; full: string };

/** Precomputed keys for one name: per-word keys, initials, and all words joined. */
export function nameKeys(name: string): NameKeys {
  const words = name
    .split(/[\s\-_.,'()]+/)
    .map(t9)
    .filter(Boolean);
  return { words, initials: words.map((w) => w[0]).join(""), full: words.join("") };
}

/** Lower is better; -1 = no match. 0 first word starts with q, 1 another word starts with q, 2 initials, 3 name keys contain q (min 3). */
export function nameScore(k: NameKeys, q: string): number {
  if (!q) return -1;
  if (k.words[0]?.startsWith(q)) return 0;
  if (k.words.some((w, i) => i > 0 && w.startsWith(q))) return 1;
  if (k.initials.startsWith(q)) return 2;
  if (k.full.startsWith(q) || (q.length >= 3 && k.full.includes(q))) return 3;
  return -1;
}

/** Number match: 4 prefix, 5 substring (min 3 digits), -1 none. `digits` is the number with non-digits removed. */
export function numberScore(digits: string, q: string): number {
  if (q.length < 3 || !digits) return -1;
  if (digits.startsWith(q)) return 4;
  return digits.includes(q) ? 5 : -1;
}

export type Entry = { contact: Contact; keys: NameKeys; nums: { number: string; digits: string }[] };
const cache = new WeakMap<Contact[], Entry[]>();

/** Built once per contacts array (a new array is created on every reload), so typing never recomputes keys. */
export function indexContacts(contacts: Contact[]): Entry[] {
  let e = cache.get(contacts);
  if (!e) {
    e = contacts.map((c) => ({
      contact: c,
      keys: nameKeys(c.name),
      nums: c.numbers.map((n) => ({ number: n.number, digits: n.number.replace(/\D/g, "") })),
    }));
    cache.set(contacts, e);
  }
  return e;
}
