// The user's address book: loaded once after sign-in and again on focus (ETag keeps that cheap).
import { create } from "zustand";
import { api } from "../api";
import { setRingtoneResolver } from "../phone/tones";
import { matchContact } from "./contacts";
import { emitAuthLost } from "./events";
import { apiUrl } from "./base";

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
};
export type ContactInput = Omit<Contact, "id" | "numbers"> & { numbers: { label: NumberLabel; number: string }[] };
export type Prefill = { name?: string; number?: string };
/** What the contact sheet is editing: an existing contact, or a new one (optionally prefilled). */
export type SheetState = { contact?: Contact; prefill?: Prefill } | null;

type S = {
  contacts: Contact[];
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
  loaded: false,
  etag: "",
  sheet: null,
  load: async () => {
    const g = gen;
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
    set({ contacts: [], loaded: false, etag: "", sheet: null });
  },
}));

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
