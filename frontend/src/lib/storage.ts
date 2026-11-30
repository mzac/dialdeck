/**
 * Browser storage policy. Every localStorage / sessionStorage key falls in one of three classes:
 *
 * DEVICE-WIDE preferences (survive sign-out, shared by whoever uses this browser; nothing personal in them):
 *   dialdeck.theme (system/light/dark/amoled), dialdeck.accent, dialdeck.contrast, dialdeck.density, dialdeck.keytones, dialdeck.region, dialdeck.ringvol, dialdeck.haptics, dialdeck.muteReminder, dialdeck.ringstyle,
 *   dialdeck.paging.delay, dialdeck.dev.* (audio/camera device ids), dialdeck.primed.* (permission primers shown),
 *   the cached UI language (lib/i18n.ts), dialdeck.settingsGroup (session, a one-shot hint),
 *   dialdeck.incall (in-call tool settings: beep, chimes, hang-up guard, post-call sheet).
 *
 * PER-USER SETTINGS (a person's own choices, kept on this device so that signing out, or an expired session, does not
 *   throw them away; keyed per user so the next person never sees or uses them): `dialdeck.<name>.<uid>` via
 *   `userKey` / `uget` / `uset`, for the names in USER_SETTINGS: recentsSeen, favorder, profile (active line), intercom
 *   (who may auto-answer), alertRing (Alert-Info ring map), ringtones (cache), dnd, checklist.hidden, forwarding.
 *   They are never wiped. Values written by older versions under the bare `dialdeck.<name>` key are moved to the first
 *   user who signs in afterwards (`adoptLegacyKeys`) instead of being dropped.
 *
 * PRIVATE USER DATA (names, numbers, what a person did): recents (`dialdeck.recents.<uid>`) are removed by an explicit
 *   Sign out (`clearUserData`), together with the sessionStorage hand-offs: the number hand-off dialdeck.dial and the
 *   call-note drafts dialdeck.callnote.<callId>. A lost or expired session (`dropSession`) removes nothing but unowned
 *   legacy keys: the same person usually signs straight back in, and the data is per-user keyed anyway.
 *
 * A new key holding anything user-specific goes in USER_SETTINGS (kept) or, if it is private activity, under
 * USER_PREFIXES (wiped on Sign out).
 */

export const userKey = (name: string, uid: number | string) => `dialdeck.${name}.${uid}`;

/** Per-user setting names (see the policy above). */
export const USER_SETTINGS = ["recentsSeen", "favorder", "profile", "intercom", "alertRing", "ringtones", "dnd", "checklist.hidden", "forwarding", "tabs", "whatsnew.seen", "tips.last", "applock"];
/** Bare keys older versions wrote (shared by everyone on the device). "dialdeck.recents" was never migrated. */
export const LEGACY_KEYS = ["dialdeck.recents", ...USER_SETTINGS.map((n) => `dialdeck.${n}`)];
const USER_SESSION_KEYS = ["dialdeck.dial"];
const USER_SESSION_PREFIXES = ["dialdeck.callnote."];

let currentUid: number | null = null;
/** Tell the storage helpers who is signed in (store.ts does this on every sign-in and sign-out). */
export function setStorageUser(uid: number | null) {
  currentUid = uid;
}
export const storageUser = () => currentUid;

/** Read a per-user setting; null when nobody is signed in or it is not set. */
export function uget(name: string): string | null {
  if (currentUid === null) return null;
  try {
    return localStorage.getItem(userKey(name, currentUid));
  } catch {
    return null;
  }
}
/** Write (or, with null, remove) a per-user setting. Does nothing when nobody is signed in. */
export function uset(name: string, value: string | null) {
  if (currentUid === null) return;
  try {
    if (value === null) localStorage.removeItem(userKey(name, currentUid));
    else localStorage.setItem(userKey(name, currentUid), value);
  } catch {
    /* storage blocked / private mode */
  }
}

/** Move values stored under the old shared keys to this user (unless they already have their own), then drop them. */
export function adoptLegacyKeys(uid: number) {
  try {
    for (const name of USER_SETTINGS) {
      const legacy = `dialdeck.${name}`;
      const v = localStorage.getItem(legacy);
      if (v === null) continue;
      if (localStorage.getItem(userKey(name, uid)) === null) localStorage.setItem(userKey(name, uid), v);
      localStorage.removeItem(legacy);
    }
    localStorage.removeItem("dialdeck.recents"); // the old single shared history: unowned, never adopted
  } catch {
    /* storage blocked */
  }
}

function wipe(store: Storage, keys: string[], prefixes: string[]) {
  try {
    for (const k of keys) store.removeItem(k);
    for (let i = store.length - 1; i >= 0; i--) {
      const k = store.key(i);
      if (k && prefixes.some((p) => k.startsWith(p))) store.removeItem(k);
    }
  } catch {
    /* storage blocked */
  }
}

/** Explicit Sign out: remove this user's call history and the session hand-offs. Their settings stay. */
export function clearUserData(uid: number | null = currentUid) {
  if (uid !== null) wipe(localStorage, [userKey("recents", uid)], []);
  wipe(sessionStorage, USER_SESSION_KEYS, USER_SESSION_PREFIXES);
  wipe(localStorage, ["dialdeck.kiosk"], []); // an explicit sign-out also ends this device's kiosk mode (lib/modes.ts)
}

/** Lost or expired session: nothing of the user is removed, only unowned legacy keys (kept apart from every user). */
export function clearLegacyKeys() {
  wipe(localStorage, LEGACY_KEYS, []);
}
