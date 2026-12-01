// Ringtone catalogue, the user's choice (synced to the server) and custom uploads.
import { useSyncExternalStore } from "react";
import { api, ApiError } from "../api";
import { forgetRingtone, getRegion, type Region, REGIONS, setDefaultRingtone, setRegion } from "../phone/tones";
import { apiUrl } from "./base";
import { uget, uset } from "./storage";
import { t } from "./i18n";

export type Builtin = { id: string; label: string; file: string; seconds: number };
export type Custom = { id: number; label: string; mime: string; size: number };
type Prefs = { ringtone: string; ring_region: string };

export const MAX_CUSTOM = 5;
export const MAX_BYTES = 2 * 1024 * 1024;
const FALLBACK = "builtin:classic";

type State = { builtins: Builtin[]; customs: Custom[]; choice: string; adminDefault: string; loaded: boolean };

function readCache(): Partial<State> {
  try {
    return JSON.parse(uget("ringtones") || "{}");
  } catch {
    return {};
  }
}

const cached = readCache();
let state: State = {
  builtins: cached.builtins ?? [],
  customs: cached.customs ?? [],
  choice: cached.choice ?? "",
  adminDefault: cached.adminDefault ?? "",
  loaded: false,
};
const listeners = new Set<() => void>();

function commit(patch: Partial<State>) {
  state = { ...state, ...patch };
  setDefaultRingtone(effectiveChoice());
  const { builtins, customs, choice, adminDefault } = state;
  uset("ringtones", JSON.stringify({ builtins, customs, choice, adminDefault }));
  listeners.forEach((fn) => fn());
}

/** What "Default" means at account level: the admin default if it's valid, else Classic. */
export function serverDefault(): string {
  const id = state.adminDefault;
  return id && (!id.startsWith("custom:") || state.customs.some((c) => `custom:${c.id}` === id)) ? id : FALLBACK;
}

/** Resolution: user pref, then admin default, then classic. A choice pointing at a deleted custom tone is skipped. */
export function effectiveChoice(): string {
  const ok = (id: string) => !id.startsWith("custom:") || state.customs.some((c) => `custom:${c.id}` === id);
  for (const id of [state.choice, state.adminDefault]) if (id && ok(id)) return id;
  return FALLBACK;
}

setDefaultRingtone(effectiveChoice());

/** Load the signed-in user's cached choice and tones (sign-in); the server answer follows. */
export function reloadRingtones() {
  const c = readCache();
  state = { ...state, customs: c.customs ?? [], choice: c.choice ?? "", adminDefault: c.adminDefault ?? "", loaded: false };
  setDefaultRingtone(effectiveChoice());
  listeners.forEach((fn) => fn());
}

/** Drop the user's choice and custom tones from memory (sign-out); the cache stays stored for its user. */
export function resetRingtones() {
  state = { ...state, customs: [], choice: "", adminDefault: "", loaded: false };
  setDefaultRingtone(effectiveChoice());
  listeners.forEach((fn) => fn());
}

export function useRingtones(): State {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => state,
  );
}

/** Load the catalogue, prefs and admin defaults. Call once at sign-in; fine to call again. Offline: keeps the cache. */
export async function loadRingtones(): Promise<void> {
  const [builtins, prefs, customs, client] = await Promise.all([
    fetch(apiUrl("/ringtones/index.json"), { credentials: "same-origin" })
      .then((r) => (r.ok ? (r.json() as Promise<Builtin[]>) : null))
      .catch(() => null),
    api.get<Prefs>("/api/me/prefs").catch(() => null),
    api.get<Custom[]>("/api/ringtones").catch(() => null),
    api.get<Record<string, unknown>>("/api/settings/client").catch(() => null),
  ]);
  const admin = client && typeof client.default_ringtone === "string" ? client.default_ringtone : "";
  const adminRegion = client && typeof client.default_ring_region === "string" ? client.default_ring_region : "";
  if (prefs) {
    serverRegion = prefs.ring_region;
    if (prefs.ring_region && prefs.ring_region in REGIONS) setRegion(prefs.ring_region as Region);
    else if (adminRegion in REGIONS && !hasLocalRegion()) setRegion(adminRegion as Region);
  }
  commit({
    builtins: builtins ?? state.builtins,
    customs: customs ?? state.customs,
    choice: prefs ? prefs.ringtone : state.choice,
    adminDefault: client ? admin : state.adminDefault,
    loaded: true,
  });
}

function hasLocalRegion() {
  try {
    return !!localStorage.getItem("dialdeck.region");
  } catch {
    return false;
  }
}

/** Save the user's ringtone ("" resets to the default). Optimistic; throws if the server refuses. */
export async function chooseRingtone(id: string): Promise<void> {
  const prev = state.choice;
  commit({ choice: id });
  try {
    await api.put<Prefs>("/api/me/prefs", { ringtone: id, ring_region: serverRegion });
  } catch (e) {
    commit({ choice: prev });
    throw e;
  }
}

let serverRegion = hasLocalRegion() ? getRegion() : "";

/** Change the ring/ringback region on this device and sync it to the account. */
export async function saveRegion(r: Region): Promise<void> {
  setRegion(r);
  serverRegion = r;
  await api.put<Prefs>("/api/me/prefs", { ringtone: state.choice, ring_region: r }).catch(() => {});
}

export async function uploadRingtone(file: File): Promise<Custom> {
  if (file.size > MAX_BYTES) throw new Error(t("shell.file.over2mb"));
  const type = file.type === "audio/x-wav" ? "audio/wav" : file.type;
  const res = await fetch(apiUrl(`/api/ringtones?label=${encodeURIComponent(file.name.slice(0, 64))}`), {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": type || "audio/mpeg" },
    body: file,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, typeof data.detail === "string" ? data.detail : res.statusText);
  commit({ customs: [...state.customs, data as Custom] });
  return data as Custom;
}

export async function deleteRingtone(id: number): Promise<void> {
  await api.del(`/api/ringtones/${id}`);
  forgetRingtone(`custom:${id}`);
  const wasChosen = state.choice === `custom:${id}`;
  commit({ customs: state.customs.filter((c) => c.id !== id), choice: wasChosen ? "" : state.choice });
}
