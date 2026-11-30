// Match a call's remote party against the user's contacts, then favorites, so calls show a name, not just digits.
import { useApp } from "../store";
import { type Contact, useContacts } from "./contactsStore";

const norm = (s: string) => s.toLowerCase().replace(/[^0-9a-z+*#]/g, "");
const digits = (s: string) => s.replace(/\D/g, "");

/** Exact match, or (for +country / trunk-prefix variants) numbers sharing their last 7+ digits. */
function sameNumber(a: string, b: string): boolean {
  const n = norm(a);
  const m = norm(b);
  if (!n || !m) return false;
  if (n === m) return true;
  if (/[a-z*#]/.test(n) || /[a-z*#]/.test(m)) return false;
  const d = digits(n);
  const e = digits(m);
  return d.length >= 7 && e.length >= 7 && (d.endsWith(e) || e.endsWith(d));
}

/** The favorite whose number equals `number`, or (for +country / trunk-prefix variants) shares its last 7+ digits. */
export function matchFavorite(number: string, favorites = useApp.getState().favorites) {
  const n = norm(number);
  if (!n) return undefined;
  return favorites.find((f) => norm(f.number) === n) ?? favorites.find((f) => sameNumber(number, f.number));
}

type Hit = { contact: Contact; number: Contact["numbers"][number] };
type Index = { exact: Map<string, Hit>; suffix: Map<string, Hit[]> };
const indexes = new WeakMap<Contact[], Index>();

/** Built once per contacts array: normalised number -> first hit, and last-7-digits -> candidates in contact order. */
function indexOf(contacts: Contact[]): Index {
  let ix = indexes.get(contacts);
  if (ix) return ix;
  ix = { exact: new Map(), suffix: new Map() };
  for (const c of contacts)
    for (const x of c.numbers) {
      const n = norm(x.number);
      if (!n) continue;
      const hit = { contact: c, number: x };
      if (!ix.exact.has(n)) ix.exact.set(n, hit);
      const d = digits(n);
      if (!/[a-z*#]/.test(n) && d.length >= 7) {
        const k = d.slice(-7);
        const list = ix.suffix.get(k);
        if (list) list.push(hit);
        else ix.suffix.set(k, [hit]);
      }
    }
  indexes.set(contacts, ix);
  return ix;
}

/**
 * The contact (and which of its numbers) matching `number`. Personal contacts win; with no explicit list, registered
 * read-only sources (household, users, CardDAV) are consulted next, in registration order.
 */
export function matchContact(number: string, contacts?: Contact[]) {
  if (contacts) return matchIn(number, contacts);
  const st = useContacts.getState();
  const own = matchIn(number, st.contacts);
  if (own) return own;
  for (const s of st.sourceContacts) {
    const hit = matchIn(number, s.contacts);
    if (hit) return hit;
  }
  return undefined;
}

/** Exact matches win over suffix matches. O(1) per lookup. */
function matchIn(number: string, contacts: Contact[]) {
  const n = norm(number);
  if (!n) return undefined;
  const ix = indexOf(contacts);
  const exact = ix.exact.get(n);
  if (exact) return exact;
  if (/[a-z*#]/.test(n)) return undefined;
  const d = digits(n);
  if (d.length < 7) return undefined;
  return ix.suffix.get(d.slice(-7))?.find((h) => sameNumber(number, h.number.number));
}

/** A readable name for a party: the user's own contact wins, then the SIP/history name (unless empty or just the number), then a favorite. */
export function displayName(number: string, name = ""): string {
  const given = name.trim();
  const contact = matchContact(number)?.contact.name;
  if (contact) return contact;
  if (given && norm(given) !== norm(number)) return given;
  return matchFavorite(number)?.name ?? given;
}

/** Whether a call/history number belongs to this contact (same rule as matching). */
export function contactHasNumber(c: Contact, number: string): boolean {
  return c.numbers.some((x) => sameNumber(x.number, number));
}

/** Pairs of personal contacts sharing a number (same digits, 3+ digits), each pair once, lower id first. */
export function findDuplicates(contacts: Contact[]): [Contact, Contact][] {
  const by = new Map<string, Contact[]>();
  for (const c of contacts)
    for (const k of new Set(c.numbers.map((n) => digits(n.number)).filter((d) => d.length >= 3))) by.set(k, [...(by.get(k) ?? []), c]);
  const seen = new Set<string>();
  const out: [Contact, Contact][] = [];
  for (const list of by.values())
    for (let i = 0; i < list.length; i++)
      for (let j = i + 1; j < list.length; j++) {
        const [a, b] = list[i].id < list[j].id ? [list[i], list[j]] : [list[j], list[i]];
        const key = `${a.id}:${b.id}`;
        if (!seen.has(key)) {
          seen.add(key);
          out.push([a, b]);
        }
      }
  return out;
}

/** Search filter shared by the Contacts page and the desktop pane: name, company, number or digits. */
export const matcher = (q: string) => {
  const needle = q.trim().toLowerCase();
  const digits = needle.replace(/\D/g, "");
  return (c: Contact) =>
    !needle ||
    c.name.toLowerCase().includes(needle) ||
    c.company.toLowerCase().includes(needle) ||
    c.numbers.some((n) => n.number.toLowerCase().includes(needle) || (digits.length > 1 && n.digits.includes(digits)));
};
