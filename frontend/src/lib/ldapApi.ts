// LDAP directory client (batch H2). The server does the searching; nothing here ever asks for "everything".
import { useEffect, useState } from "react";
import { api } from "../api";

export type LdapPerson = { name: string; numbers: string[] };
export type LdapSuggestion = { key: string; name: string; number: string };

const MIN_QUERY = 2;
let known: boolean | null = null; // null = unknown, false = the server said LDAP is off (stop asking until reload)
const cache = new Map<string, LdapPerson[]>();

/** People matching `q` (min 2 chars). Cached per session, [] when LDAP is off or the directory is unreachable. */
export async function searchLdap(q: string): Promise<LdapPerson[]> {
  const key = q.trim().toLowerCase();
  if (known === false || key.length < MIN_QUERY) return [];
  const hit = cache.get(key);
  if (hit) return hit;
  try {
    const r = await api.get<{ enabled: boolean; results: LdapPerson[] }>(`/api/directory/ldap?q=${encodeURIComponent(q.trim())}`);
    known = r.enabled;
    if (cache.size > 200) cache.clear();
    cache.set(key, r.results);
    return r.results;
  } catch {
    return []; // 429 / 502: just show nothing from the directory
  }
}

const lookups = new Map<string, string | null>();

/** Reverse lookup for an incoming-call name fallback ("" when unknown). Cached; safe to call on every ring. */
export async function ldapLookup(number: string): Promise<string> {
  const d = number.replace(/\D/g, "");
  if (known === false || d.length < 4) return "";
  if (lookups.has(d)) return lookups.get(d) ?? "";
  try {
    const r = await api.get<{ enabled: boolean; name: string | null }>(`/api/directory/ldap/lookup?number=${encodeURIComponent(number)}`);
    known = r.enabled;
    if (lookups.size > 500) lookups.clear();
    lookups.set(d, r.name);
    return r.name ?? "";
  } catch {
    return "";
  }
}

/** Debounced directory search for a text box (SearchSheet). */
export function useLdapSearch(q: string, delay = 250): LdapPerson[] {
  const [people, setPeople] = useState<LdapPerson[]>([]);
  useEffect(() => {
    if (q.trim().length < MIN_QUERY) return;
    let live = true;
    const id = window.setTimeout(() => void searchLdap(q).then((p) => live && setPeople(p)), delay);
    return () => {
      live = false;
      window.clearTimeout(id);
    };
  }, [q, delay]);
  return q.trim().length < MIN_QUERY ? [] : people;
}

/**
 * Hook for the dialer suggestions (integrator: merge after contacts/favorites, in a "directory" slot). Only digit
 * strings of 3+ digits are looked up, so typing a short prefix never queries the server.
 */
export function useLdapSuggestions(number: string): LdapSuggestion[] {
  const digits = number.replace(/\D/g, "");
  const people = useLdapSearch(/^[\d\s+\-().*#]+$/.test(number.trim()) && digits.length >= 3 ? digits : "", 400);
  return people.flatMap((p) => p.numbers.slice(0, 1).map((n) => ({ key: `ldap:${p.name}:${n}`, name: p.name, number: n }))).slice(0, 4);
}

/** Admin: try the saved settings. */
export const testLdap = () => api.post<{ ok: boolean; message: string }>("/api/admin/ldap/test");
