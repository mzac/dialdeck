// The user's address book: loaded once after sign-in and again on focus (ETag keeps that cheap).
import { create } from "zustand";
import { api } from "../api";
import { setRingtoneResolver } from "../phone/tones";
import { matchContact } from "./contacts";
import { emitAuthLost } from "./events";
import { apiUrl } from "./base";
import { loadCards } from "./carddavApi";

export type NumberLabel = "mobile" | "work" | "home" | "other" | "sip";
export const LABELS: NumberLabel[] = ["mobile", "work", "home", "other", "sip"];
export type ContactNumber = { label: NumberLabel; number: string; digits: string };
export type Contact = {
  id: number;
  name: string;
  company: string;
  notes: string;
  ringtone: string;
  preferred_profile_id: number | null;
  numbers: ContactNumber[];
  /** Set on contacts that come from a registered source (household, users, CardDAV...): read-only, shown with a badge. */
  source?: string;
  readOnly?: boolean;
  badge?: string;
};
export type ContactInput = Omit<Contact, "id" | "numbers"> & { numbers: { label: NumberLabel; number: string }[] };
export type Prefill = { name?: string; number?: string };
/** What the contact sheet is editing: an existing contact, or a new one (optionally prefilled). */
export type SheetState = { contact?: Contact; prefill?: Prefill } | null;

export type SourceOpts = { readOnly?: boolean; badge?: string };
type Source = SourceOpts & { id: string; loader: () => Promise<Contact[]> };
const sources: Source[] = []; // registration order = lookup priority after the user's own contacts

type S = {
  contacts: Contact[];
  /** One entry per registered source, in registration order (stable arrays: the match index is memoized on them). */
  sourceContacts: { id: string; badge: string; readOnly: boolean; contacts: Contact[] }[];
  loadSources: () => Promise<void>;
  loaded: boolean;
  etag: string;
  sheet: SheetState;
  load: () => Promise<void>;
  save: (id: number | null, body: ContactInput) => Promise<Contact>;
  remove: (id: number) => Promise<void>;
  bulkRemove: (ids: number[]) => Promise<void>;
  reset: () => void;
};

let gen = 0; // bumped by reset(): responses that started before a reset (another user) are ignored

export const useContacts = create<S>((set, get) => ({
  contacts: [],
  sourceContacts: [],
  loadSources: async () => {
    const g = gen;
    const prev = get().sourceContacts;
    const next = await Promise.all(
      sources.map(async (src) => {
        const old = prev.find((p) => p.id === src.id);
        const head = { id: src.id, badge: src.badge ?? src.id, readOnly: src.readOnly ?? true };
        try {
          const list = (await src.loader()).map((c) => ({ ...c, source: head.id, readOnly: head.readOnly, badge: c.badge ?? head.badge }));
          // keep the old array when nothing changed so the match index is not rebuilt
          if (old && JSON.stringify(old.contacts) === JSON.stringify(list)) return old;
          return { ...head, contacts: list };
        } catch {
          return old ?? { ...head, contacts: [] };
        }
      }),
    );
    if (g === gen) set({ sourceContacts: next });
  },
  loaded: false,
  etag: "",
  sheet: null,
  load: async () => {
    const g = gen;
    void get().loadSources();
    try {
      const res = await fetch(apiUrl("/api/contacts"), {
        credentials: "same-origin",
        headers: get().etag ? { "If-None-Match": get().etag } : undefined,
      });
      if (g !== gen || res.status === 304) return;
      if (res.status === 401) return emitAuthLost();
      if (!res.ok) return;
      const data = (await res.json()) as Contact[];
      if (g !== gen) return;
      set({ contacts: data, loaded: true, etag: res.headers.get("ETag") ?? "" });
    } catch {
      /* offline: keep what we have */
    }
  },
  save: async (id, body) => {
    const c = id === null ? await api.post<Contact>("/api/contacts", body) : await api.put<Contact>(`/api/contacts/${id}`, body);
    set({ etag: "" });
    await get().load();
    return c;
  },
  remove: async (id) => {
    await api.del(`/api/contacts/${id}`);
    set({ etag: "", contacts: get().contacts.filter((c) => c.id !== id) });
    await get().load();
  },
  bulkRemove: async (ids) => {
    await api.post("/api/contacts/bulk-delete", { ids });
    set({ etag: "" });
    await get().load();
  },
  reset: () => {
    gen++;
    set({ contacts: [], sourceContacts: [], loaded: false, etag: "", sheet: null });
    dirCache = null;
  },
}));

/**
 * Register a read-only contact source (household directory, DialDeck users, CardDAV...). Personal contacts always win
 * name matching; sources are consulted in registration order. Use negative ids so they never clash with personal ones.
 * Registering the same id again replaces the earlier loader.
 */
export function registerContactSource(id: string, loader: () => Promise<Contact[]>, opts: SourceOpts = {}) {
  const src = { id, loader, readOnly: opts.readOnly ?? true, badge: opts.badge ?? id };
  const i = sources.findIndex((s) => s.id === id);
  if (i >= 0) sources[i] = src;
  else sources.push(src);
}

type Directory = {
  shared: { id: number; name: string; company: string; notes: string; numbers: ContactNumber[] }[];
  users: { user_id: number; name: string; extension: string }[];
};
let dirCache: { at: number; etag: string; data: Directory } | null = null;
let dirInflight: Promise<Directory> | null = null;

/** One GET /api/directory feeds both built-in sources (ETag-cached, in-flight deduplicated). */
function fetchDirectory(): Promise<Directory> {
  if (dirInflight) return dirInflight;
  if (dirCache && Date.now() - dirCache.at < 3000) return Promise.resolve(dirCache.data);
  const g = gen;
  const run = (async () => {
    const res = await fetch(apiUrl("/api/directory"), {
      credentials: "same-origin",
      headers: dirCache?.etag ? { "If-None-Match": dirCache.etag } : undefined,
    });
    if (res.status === 304 && dirCache) {
      dirCache.at = Date.now();
      return dirCache.data;
    }
    if (!res.ok) throw new Error("directory unavailable");
    const data = (await res.json()) as Directory;
    if (g === gen) dirCache = { at: Date.now(), etag: res.headers.get("ETag") ?? "", data };
    return data;
  })();
  dirInflight = run;
  const done = () => {
    if (dirInflight === run) dirInflight = null;
  };
  run.then(done, done);
  return run;
}

registerContactSource(
  "shared",
  async () =>
    (await fetchDirectory()).shared.map((s) => ({
      id: -s.id,
      name: s.name,
      company: s.company,
      notes: s.notes,
      ringtone: "",
      preferred_profile_id: null,
      numbers: s.numbers,
    })),
  { readOnly: true, badge: "Household" },
);
registerContactSource(
  "users",
  async () =>
    (await fetchDirectory()).users.map((u) => ({
      id: -(1_000_000 + u.user_id),
      name: u.name,
      company: "",
      notes: "",
      ringtone: "",
      preferred_profile_id: null,
      numbers: [{ label: "work" as NumberLabel, number: u.extension, digits: u.extension.replace(/\D/g, "") }],
    })),
  { readOnly: true, badge: "User" },
);

registerContactSource(
  "carddav",
  async () =>
    (await loadCards()).map((c) => ({
      id: -(2_000_000 + c.id),
      name: c.name,
      company: c.company,
      notes: "",
      ringtone: "",
      preferred_profile_id: null,
      badge: c.badge,
      numbers: c.numbers.map((n) => ({ label: (LABELS as string[]).includes(n.label) ? (n.label as NumberLabel) : "other", number: n.number, digits: n.digits })),
    })),
  { readOnly: true, badge: "Address book" },
);

/** Open the add-contact sheet from anywhere (Recents menu, in-call name tap). Needs `<ContactSheetHost/>` mounted. */
export function openAddContact(prefill?: Prefill) {
  useContacts.setState({ sheet: { prefill } });
}

export function openEditContact(contact: Contact) {
  useContacts.setState({ sheet: { contact } });
}

export function closeContactSheet() {
  useContacts.setState({ sheet: null });
}

// Incoming calls from a contact with their own ringtone use it; everyone else gets the user's default.
setRingtoneResolver((remote) => matchContact(remote)?.contact.ringtone || undefined);
