// Suggestion + global-search logic for the dialer (pure; the UI lives in DialSuggestions / SearchSheet).
import { t } from "./i18n";
import type { Favorite } from "../api";
import type { Recent } from "../phone/engine";
import type { Contact } from "./contactsStore";
import { indexContacts, nameKeys, nameScore, numberScore } from "./t9";

export type Suggestion = { key: string; name: string; number: string; source: "contact" | "favorite" | "recent"; score: number };
export const MAX_SUGGESTIONS = 4;

const digitsOf = (s: string) => s.replace(/\D/g, "");
const SOURCE_RANK = { contact: 0, favorite: 1, recent: 2 };

/**
 * Up to 4 suggestions for the digits typed so far. Name matching starts at 2 digits, number substrings at 3.
 * Contacts, then favorites, then the last 100 recents (numbers already suggested are skipped).
 */
export function suggest(query: string, contacts: Contact[], favorites: Favorite[], recents: Recent[]): Suggestion[] {
  const q = query.replace(/[\s\-().]/g, "");
  if (!/^\d{2,}$/.test(q)) return [];
  const out: Suggestion[] = [];
  const seen = new Set<string>();
  const push = (s: Suggestion) => {
    const d = digitsOf(s.number) || s.number;
    if (seen.has(d)) return;
    seen.add(d);
    out.push(s);
  };

  const hits: Suggestion[] = [];
  for (const e of indexContacts(contacts)) {
    const ns = nameScore(e.keys, q);
    let best: Suggestion | null = null;
    for (const n of e.nums) {
      const s = numberScore(n.digits, q);
      const score = ns >= 0 ? ns : s;
      if (score < 0) continue;
      if (!best || score < best.score) best = { key: `c${e.contact.id}:${n.number}`, name: e.contact.name, number: n.number, source: "contact", score };
      if (ns >= 0) break; // a name match uses the contact's first number
    }
    if (best) hits.push(best);
  }
  for (const f of favorites) {
    const ns = nameScore(nameKeys(f.name), q);
    const score = ns >= 0 ? ns : numberScore(digitsOf(f.number), q);
    if (score >= 0) hits.push({ key: `f${f.id}`, name: f.name, number: f.number, source: "favorite", score });
  }
  hits.sort((a, b) => a.score - b.score || SOURCE_RANK[a.source] - SOURCE_RANK[b.source] || a.name.localeCompare(b.name));
  for (const h of hits) {
    push(h);
    if (out.length >= MAX_SUGGESTIONS) return out;
  }
  for (const r of recents.slice(0, 100)) {
    if (numberScore(digitsOf(r.remote), q) < 0) continue;
    push({ key: `r${r.at}`, name: r.remoteName && digitsOf(r.remoteName) !== digitsOf(r.remote) ? r.remoteName : "", number: r.remote, source: "recent", score: 5 });
    if (out.length >= MAX_SUGGESTIONS) break;
  }
  return out;
}

// ---- Global search ----

export type HistoryCall = { id: number; direction: "in" | "out"; remote_number: string; remote_name: string; started_at: number; disposition: string | null };
export type VoicemailBox = { profile_id: number; number: string };
export type SearchHit = { key: string; group: "Contacts" | "Favorites" | "Recent calls" | "Voicemail"; name: string; number: string; detail?: string };

/** Case-insensitive substring over name/company/numbers; digit-only queries also match numbers by digits and names by T9. */
export function searchAll(
  query: string,
  contacts: Contact[],
  favorites: Favorite[],
  history: HistoryCall[],
  voicemail: VoicemailBox[],
  nameOf: (number: string, given: string) => string,
  limit = 8,
): SearchHit[] {
  const raw = query.trim().toLowerCase();
  if (!raw) return [];
  const qd = digitsOf(raw);
  const digitQuery = /^[\d\s+\-().*#]+$/.test(raw) && qd.length > 0;
  const t9q = digitQuery ? qd : "";
  const numMatch = (n: string) => (digitQuery ? digitsOf(n).includes(qd) : n.toLowerCase().includes(raw));
  const hits: SearchHit[] = [];
  const seen = new Set<string>();

  let count = 0;
  for (const e of indexContacts(contacts)) {
    const c = e.contact;
    const num = c.numbers.find((n) => numMatch(n.number));
    const text = c.name.toLowerCase().includes(raw) || c.company.toLowerCase().includes(raw);
    const t9m = t9q.length >= 2 && nameScore(e.keys, t9q) >= 0;
    if (!text && !t9m && !num) continue;
    const n = num ?? c.numbers[0];
    if (!n) continue;
    seen.add(digitsOf(n.number) || n.number);
    hits.push({ key: `c${c.id}`, group: "Contacts", name: c.name, number: n.number, detail: c.company || n.label });
    if (++count >= limit) break;
  }
  count = 0;
  for (const f of favorites) {
    if (!f.name.toLowerCase().includes(raw) && !numMatch(f.number)) continue;
    const d = digitsOf(f.number) || f.number;
    if (seen.has(d)) continue;
    seen.add(d);
    hits.push({ key: `f${f.id}`, group: "Favorites", name: f.name, number: f.number });
    if (++count >= limit) break;
  }
  count = 0;
  for (const h of history) {
    const name = nameOf(h.remote_number, h.remote_name);
    if (!name.toLowerCase().includes(raw) && !numMatch(h.remote_number)) continue;
    const d = digitsOf(h.remote_number) || h.remote_number;
    if (seen.has(d)) continue;
    seen.add(d);
    hits.push({ key: `h${h.id}`, group: "Recent calls", name: name || h.remote_number, number: h.remote_number, detail: h.disposition === "missed" ? t("history.disposition.missed") : undefined });
    if (++count >= limit) break;
  }
  if ("voicemail".includes(raw) || voicemail.some((v) => v.number && numMatch(v.number))) {
    const v = voicemail.find((b) => b.number);
    if (v) hits.push({ key: "vm", group: "Voicemail", name: "Voicemail", number: v.number });
  }
  return hits;
}

/** "just now", "5 min ago", "3 h ago". */
export function ago(ms: number, now = Date.now()): string {
  const m = Math.floor((now - ms) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  return `${Math.floor(m / 60)} h ago`;
}

/** The newest unseen missed incoming call under 24 h old that has not been called back or answered since. */
export function callbackCandidate(history: HistoryCall[], seenAt: number, now = Date.now()): HistoryCall | null {
  const sorted = [...history].sort((a, b) => b.started_at - a.started_at);
  const m = sorted.find((c) => c.direction === "in" && c.disposition === "missed" && c.started_at > seenAt && now - c.started_at < 86400000);
  if (!m) return null;
  const d = digitsOf(m.remote_number) || m.remote_number;
  const later = sorted.some((c) => c.started_at > m.started_at && (digitsOf(c.remote_number) || c.remote_number) === d && (c.direction === "out" || c.disposition === "answered"));
  return later ? null : m;
}
