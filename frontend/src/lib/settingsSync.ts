/**
 * Settings sync (#191): the portable browser settings follow a person across their devices.
 *
 * Only the keys in SYNC_KEYS travel, and that list is the whole policy: a key that is not in it never leaves this
 * browser. NEVER add device ids (`dialdeck.dev.*`), audio device or processing choices (`dialdeck.audio`), the app-lock
 * setting, permission primers, ring volume or anything that is a running state (DND) or private activity (recents).
 * To sync a new setting, add one line to SYNC_KEYS (the server accepts any `dialdeck.<name>` that is not on its own
 * deny list, see backend/accountio.py).
 *
 * Mechanics: last write wins on `updated_at` (ms, the writing browser's clock). On sign-in the newer side wins: the
 * server copy is applied here, or this browser's copy is pushed. After that, any write to a synced key (seen by
 * wrapping Storage.setItem/removeItem) schedules a debounced push. `startSettingsSync()` returns the cleanup.
 */
import { api } from "../api";
import { storageUser, userKey } from "./storage";

export type SyncKey = {
  /** Full portable key `dialdeck.<name>` (also the localStorage key; for `user` keys the key is `userKey(<name>, uid)`). */
  name: string;
  /** Stored per user on this device (see storage.ts USER_SETTINGS) instead of one value for the whole browser. */
  user?: boolean;
  /** Fields of a JSON value that stay on this device (never sent, never overwritten by a remote copy). */
  omit?: string[];
};

export const SYNC_KEYS: SyncKey[] = [
  { name: "dialdeck.theme" }, // light / dark / system
  { name: "dialdeck.region" }, // ring-tone region
  { name: "dialdeck.haptics" },
  { name: "dialdeck.muteReminder" },
  { name: "dialdeck.ringstyle", omit: ["ringHere"] }, // "ring on this device" is a per-device choice
  { name: "dialdeck.paging.delay" },
  { name: "dialdeck.incall" }, // in-call toggles: hold beep, chimes, hang-up guard, post-call sheet
  { name: "dialdeck.intercom", user: true }, // who may auto-answer, chime, max seconds
  { name: "dialdeck.alertRing", user: true }, // Alert-Info ring map
  { name: "dialdeck.checklist.hidden", user: true },
  // Added by the appearance batch (N1): { name: "dialdeck.accent" }, { name: "dialdeck.amoled" }, { name: "dialdeck.highContrast" },
  // { name: "dialdeck.density" }, { name: "dialdeck.firstTab" }, { name: "dialdeck.largeText" }, ... use the exact localStorage names it picks.
];

const DEBOUNCE_MS = 1500;
export const portableKey = (k: SyncKey) => k.name;
const localKey = (k: SyncKey, uid: number) => (k.user ? userKey(k.name.slice("dialdeck.".length), uid) : k.name);

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
export type SyncDoc = Record<string, string>;
export type Remote = { data: SyncDoc; updated_at: number; applied?: boolean };

const parseObj = (s: string | null): Record<string, unknown> | null => {
  if (s === null) return null;
  try {
    const v: unknown = JSON.parse(s);
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
};

/** The portable document for `uid`: allowlisted keys that are set, with device-only fields removed. */
export function collect(store: Store, uid: number, keys: SyncKey[] = SYNC_KEYS): SyncDoc {
  const out: SyncDoc = {};
  for (const k of keys) {
    let v = store.getItem(localKey(k, uid));
    if (v === null) continue;
    if (k.omit?.length) {
      const o = parseObj(v);
      if (o) {
        for (const f of k.omit) delete o[f];
        v = JSON.stringify(o);
      }
    }
    out[portableKey(k)] = v;
  }
  return out;
}

/** Write a remote document into storage. Only allowlisted keys are touched. Returns the keys that changed. */
export function applyDoc(store: Store, uid: number, doc: SyncDoc, keys: SyncKey[] = SYNC_KEYS): string[] {
  const changed: string[] = [];
  for (const k of keys) {
    const pk = portableKey(k);
    const lk = localKey(k, uid);
    const cur = store.getItem(lk);
    if (!(pk in doc)) {
      if (cur !== null) {
        store.removeItem(lk); // removed on another device
        changed.push(pk);
      }
      continue;
    }
    let next = doc[pk]!;
    if (typeof next !== "string") continue;
    if (k.omit?.length) {
      const remote = parseObj(next);
      const local = parseObj(cur) ?? {};
      if (remote) {
        for (const f of k.omit) if (f in local) remote[f] = local[f];
        next = JSON.stringify(remote);
      }
    }
    if (next !== cur) {
      store.setItem(lk, next);
      changed.push(pk);
    }
  }
  return changed;
}

export type Decision = "pull" | "push" | "none";
/** Last write wins. A browser that never synced (localAt 0) pulls when the server has settings, else pushes its own. */
export function decide(localAt: number, remoteAt: number, localHasData: boolean): Decision {
  if (remoteAt > localAt) return "pull";
  if (localAt > remoteAt) return "push";
  return remoteAt === 0 && localHasData ? "push" : "none";
}

// ---- runtime -----------------------------------------------------------------------------------------------------

const AT_KEY = (uid: number) => `dialdeck.sync.at.${uid}`; // when this browser's copy was last written / synced
const readAt = (uid: number) => Number(localStorage.getItem(AT_KEY(uid))) || 0;
const writeAt = (uid: number, at: number) => localStorage.setItem(AT_KEY(uid), String(at));

let applying = false; // our own writes must not schedule a push
let lastSent = "";
let timer: ReturnType<typeof setTimeout> | null = null;
const listeners = new Set<(changed: string[]) => void>();

/** Called after a remote copy changed local settings (re-read them: theme, intercom, ...). Returns the unsubscribe. */
export function onSettingsApplied(fn: (changed: string[]) => void): () => void {
  listeners.add(fn);
  return () => void listeners.delete(fn);
}

function applyRemote(uid: number, r: Remote): string[] {
  applying = true;
  let changed: string[] = [];
  try {
    changed = applyDoc(localStorage, uid, r.data);
    writeAt(uid, r.updated_at);
  } finally {
    applying = false;
  }
  lastSent = JSON.stringify(collect(localStorage, uid));
  if (changed.length) listeners.forEach((fn) => fn(changed));
  return changed;
}

async function push(uid: number): Promise<void> {
  const doc = collect(localStorage, uid);
  const body = JSON.stringify(doc);
  if (body === lastSent) return;
  const at = Date.now();
  const r = await api.put<Remote>("/api/account/ui-prefs", { data: doc, updated_at: at });
  if (r.applied === false) applyRemote(uid, r); // another device wrote later: its copy wins
  else {
    lastSent = body;
    writeAt(uid, r.updated_at);
  }
}

function schedule() {
  const uid = storageUser();
  if (uid === null) return;
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => {
    timer = null;
    if (storageUser() === uid) void push(uid).catch(() => {});
  }, DEBOUNCE_MS);
}

/** True when `key` (a raw localStorage key) belongs to a synced setting of the signed-in user. */
export function isSyncedKey(key: string, uid: number | null = storageUser(), keys: SyncKey[] = SYNC_KEYS): boolean {
  return uid !== null && keys.some((k) => key === localKey(k, uid));
}

/** Sign-in: reconcile this browser with the server. Resolves with the keys changed here (empty when none). */
export async function syncOnSignIn(): Promise<string[]> {
  const uid = storageUser();
  if (uid === null) return [];
  try {
    const r = await api.get<Remote>("/api/account/ui-prefs");
    const local = collect(localStorage, uid);
    // a browser that was never synced adopts the server copy; otherwise the newer side wins
    const d = decide(readAt(uid), r.updated_at, Object.keys(local).length > 0);
    if (d === "pull") return applyRemote(uid, r);
    lastSent = d === "push" ? "" : JSON.stringify(local);
    if (d === "push") await push(uid);
  } catch {
    /* offline or older server: local settings keep working */
  }
  return [];
}

/** Watch writes to synced keys and push them (debounced). Call once; returns the cleanup. */
export function startSettingsSync(): () => void {
  if (typeof Storage === "undefined") return () => {};
  const proto = Storage.prototype;
  const set = proto.setItem;
  const del = proto.removeItem;
  const touched = (store: Storage, key: string) => {
    if (applying || store !== localStorage || !isSyncedKey(key)) return;
    const uid = storageUser();
    if (uid !== null) writeAt(uid, Date.now());
    schedule();
  };
  proto.setItem = function (this: Storage, key: string, value: string) {
    set.call(this, key, value);
    touched(this, key);
  };
  proto.removeItem = function (this: Storage, key: string) {
    del.call(this, key);
    touched(this, key);
  };
  return () => {
    proto.setItem = set;
    proto.removeItem = del;
    if (timer) clearTimeout(timer);
    timer = null;
  };
}
