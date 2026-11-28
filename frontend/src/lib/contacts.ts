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

/** The contact (and which of its numbers) matching `number`; exact matches win over suffix matches. */
export function matchContact(number: string, contacts: Contact[] = useContacts.getState().contacts) {
  const n = norm(number);
  if (!n) return undefined;
  for (const c of contacts) for (const x of c.numbers) if (norm(x.number) === n) return { contact: c, number: x };
  for (const c of contacts) for (const x of c.numbers) if (sameNumber(number, x.number)) return { contact: c, number: x };
  return undefined;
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
