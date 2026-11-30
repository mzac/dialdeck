/**
 * Settings sync (#191): the portable browser settings follow a person across their devices.
 *
 * Only the keys in SYNC_KEYS travel, and that list is the whole policy: a key that is not in it never leaves this
 * browser. NEVER add device ids (`dialdeck.dev.*`), audio device or processing choices (`dialdeck.audio`), the app-lock
 * setting, permission primers, ring volume, who may auto-answer (`intercom`, a per-device decision) or anything that is
 * a running state (DND) or private activity (recents). To sync a new setting, add one line to SYNC_KEYS (the server
 * accepts any `dialdeck.<name>` that is not on its own deny list, see backend/accountio.py).
 *
 * Mechanics: the SERVER stamps `updated_at`; a push carries `base`, the stamp this browser last saw, and the server
 * answers 409 with its copy when somebody wrote since (then this browser pulls). On sign-in the server copy is applied
 * when it is newer than what this browser last saw, or this browser's changes are pushed when it has unsent ones.
 * Device-wide keys belong to whoever last synced on this browser (`dialdeck.sync.owner`): when a different person signs
 * in they are reset first, so one person's device-wide settings never end up in another's account. Keys missing from a
 * remote copy are never deleted locally. After sign-in any write to a synced key (seen by wrapping
 * Storage.setItem/removeItem) schedules a debounced push. `startSettingsSync()` returns the cleanup.
 */
import { api, ApiError } from "../api";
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
  { name: "dialdeck.accent" }, // appearance batch (N1)
  { name: "dialdeck.contrast" },
  { name: "dialdeck.density" },
  { name: "dialdeck.keytones" },
  { name: "dialdeck.region" }, // ring-tone region
  { name: "dialdeck.haptics" },
  { name: "dialdeck.muteReminder" },
  { name: "dialdeck.ringstyle", omit: ["ringHere"] }, // "ring on this device" is a per-device choice
  { name: "dialdeck.paging.delay" },
  { name: "dialdeck.incall" }, // in-call toggles: hold beep, chimes, hang-up guard, post-call sheet
  { name: "dialdeck.alertRing", user: true }, // Alert-Info ring map
  { name: "dialdeck.checklist.hidden", user: true },
  { name: "dialdeck.tabs", user: true }, // first tab / tab bar (N2)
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

/** Write a remote document into storage. Only allowlisted keys PRESENT in it are touched (never deleted because they
 * are missing: an older client with a shorter list must not wipe newer keys). Returns the keys that changed. */
export function applyDoc(store: Store, uid: number, doc: SyncDoc, keys: SyncKey[] = SYNC_KEYS): string[] {
  const changed: string[] = [];
  for (const k of keys) {
    const pk = portableKey(k);
    if (!(pk in doc) || typeof doc[pk] !== "string") continue;
    const lk = localKey(k, uid);
    const cur = store.getItem(lk);
    let next = doc[pk]!;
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

/** Remove the device-wide synced keys (back to defaults). Per-user keys are left: they are keyed by user already. */
export function clearDeviceKeys(store: Store, keys: SyncKey[] = SYNC_KEYS): string[] {
  const gone: string[] = [];
  for (const k of keys) {
    if (k.user || store.getItem(k.name) === null) continue;
    store.removeItem(k.name);
    gone.push(k.name);
  }
  return gone;
}

export type Decision = "pull" | "push" | "none";
/** What sign-in does. `ownerChanged`: the device-wide values on this browser were last synced for someone else. */
export function decide(p: { seenAt: number; remoteAt: number; dirty: boolean; localHasData: boolean; ownerChanged: boolean }): Decision {
  if (p.ownerChanged) return "pull";
  if (p.remoteAt > p.seenAt) return "pull";
  if (p.dirty) return "push";
  return p.remoteAt === 0 && p.localHasData ? "push" : "none";
}

// ---- sync state kept in storage ------------------------------------------------------------------------------------

const OWNER_KEY = "dialdeck.sync.owner";
const SEEN_KEY = (uid: number) => `dialdeck.sync.seen.${uid}`; // the server stamp this browser last saw
const DIRTY_KEY = (uid: number) => `dialdeck.sync.dirty.${uid}`; // 1 = synced keys changed since the last sync

/**
 * Sign-in reconciliation on `store` (pure of network): applies the server copy when it wins and says what is left to do.
 * Returns the action ("push" means: send this browser's copy now) and the keys changed locally.
 */
export function reconcile(store: Store, uid: number, remote: Remote, keys: SyncKey[] = SYNC_KEYS): { action: Decision; changed: string[] } {
  const owner = store.getItem(OWNER_KEY);
  const ownerChanged = owner !== null && owner !== String(uid);
  let changed: string[] = [];
  if (ownerChanged) changed = clearDeviceKeys(store, keys); // never carry the previous person's device-wide values over
  const local = collect(store, uid, keys);
  const action = decide({
    seenAt: ownerChanged ? 0 : Number(store.getItem(SEEN_KEY(uid))) || 0,
    remoteAt: remote.updated_at,
    dirty: store.getItem(DIRTY_KEY(uid)) === "1" && !ownerChanged,
    localHasData: Object.keys(local).length > 0,
    ownerChanged,
  });
  if (action === "pull") {
    changed = [...new Set([...changed, ...applyDoc(store, uid, remote.data, keys)])];
    store.setItem(SEEN_KEY(uid), String(remote.updated_at));
    store.removeItem(DIRTY_KEY(uid));
  }
  store.setItem(OWNER_KEY, String(uid));
  return { action, changed };
}

// ---- runtime -------------------------------------------------------------------------------------------------------

let applying = false; // our own writes must not schedule a push
let lastSent = "";
let timer: ReturnType<typeof setTimeout> | null = null;
const listeners = new Set<(changed: string[]) => void>();

/** Called after a remote copy changed local settings (re-read them: theme, appearance, ...). Returns the unsubscribe. */
export function onSettingsApplied(fn: (changed: string[]) => void): () => void {
  listeners.add(fn);
  return () => void listeners.delete(fn);
}

async function pull(uid: number): Promise<string[]> {
  const r = await api.get<Remote>("/api/account/ui-prefs");
  let changed: string[] = [];
  applying = true;
  try {
    changed = applyDoc(localStorage, uid, r.data);
    localStorage.setItem(SEEN_KEY(uid), String(r.updated_at));
    localStorage.removeItem(DIRTY_KEY(uid));
    localStorage.setItem(OWNER_KEY, String(uid));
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
  try {
    const r = await api.put<Remote>("/api/account/ui-prefs", { data: doc, base: Number(localStorage.getItem(SEEN_KEY(uid))) || 0 });
    lastSent = body;
    localStorage.setItem(SEEN_KEY(uid), String(r.updated_at));
    localStorage.removeItem(DIRTY_KEY(uid));
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) await pull(uid); // another device wrote since: its copy wins
    else throw e;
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
    applying = true;
    let res: ReturnType<typeof reconcile>;
    try {
      res = reconcile(localStorage, uid, r);
    } finally {
      applying = false;
    }
    lastSent = res.action === "push" ? "" : JSON.stringify(collect(localStorage, uid));
    if (res.changed.length) listeners.forEach((fn) => fn(res.changed));
    if (res.action === "push") await push(uid);
    return res.changed;
  } catch {
    return []; // offline or older server: local settings keep working
  }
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
    if (uid !== null) set.call(localStorage, DIRTY_KEY(uid), "1");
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
