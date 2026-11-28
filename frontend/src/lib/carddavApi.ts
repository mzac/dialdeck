import { apiUrl } from "./base";
import { api } from "../api";

/** Read-only CardDAV address books. The password is write-only: the server never returns it. */

export type CarddavAccount = {
  id: number;
  label: string;
  url: string;
  username: string;
  has_password: boolean;
  enabled: boolean;
  card_count: number;
  last_error: string;
  last_sync_at: number | null;
};

export type CarddavCard = {
  id: number;
  account_id: number;
  source: "carddav";
  badge: string; // the address book's label
  name: string;
  company: string;
  numbers: { label: string; number: string; digits: string }[];
};

export type AccountBody = { label: string; url: string; username: string; password?: string; enabled?: boolean };

export const carddavApi = {
  list: () => api.get<{ enabled: boolean; accounts: CarddavAccount[] }>("/api/carddav/accounts"),
  create: (b: AccountBody) => api.post<CarddavAccount>("/api/carddav/accounts", b),
  update: (id: number, b: AccountBody) => api.put<CarddavAccount>(`/api/carddav/accounts/${id}`, b),
  remove: (id: number) => api.del<void>(`/api/carddav/accounts/${id}`),
  sync: (id: number) => api.post<CarddavAccount>(`/api/carddav/accounts/${id}/sync`),
};

/** For H3's registerContactSource("carddav", loadCards, { readOnly: true, badge }). Honours the ETag. */
let cardsEtag = "";
let cardsCache: CarddavCard[] = [];
export async function loadCards(): Promise<CarddavCard[]> {
  const res = await fetch(apiUrl("/api/carddav/cards"), {
    credentials: "same-origin",
    headers: cardsEtag ? { "If-None-Match": cardsEtag } : undefined,
  });
  if (res.status === 304 || !res.ok) return cardsCache;
  cardsCache = (await res.json()) as CarddavCard[];
  cardsEtag = res.headers.get("etag") ?? "";
  return cardsCache;
}
