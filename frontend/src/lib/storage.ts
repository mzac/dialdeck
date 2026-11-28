/**
 * Browser storage policy. Every localStorage / sessionStorage key falls in one of two classes:
 *
 * DEVICE-WIDE preferences (survive sign-out, shared by whoever uses this browser; nothing personal in them):
 *   dialdeck.theme, dialdeck.region, dialdeck.ringvol, dialdeck.haptics, dialdeck.muteReminder, dialdeck.ringstyle,
 *   dialdeck.paging.delay, dialdeck.dev.* (audio/camera device ids), dialdeck.primed.* (permission primers shown),
 *   the cached UI language (lib/i18n.ts), dialdeck.settingsGroup (session, a one-shot hint),
 *   dialdeck.incall (in-call tool settings: beep, chimes, hang-up guard, post-call sheet).
 *
 * USER DATA (names, numbers, per-account choices): must never leak to the next person on a shared device.
 *   Keyed per user (`userKey`) where the owner is known, and wiped by `clearUserData()` on logout / dropSession:
 *   dialdeck.recents.<uid> (call history), dialdeck.recentsSeen, dialdeck.favorder, dialdeck.profile,
 *   dialdeck.intercom, dialdeck.alertRing, dialdeck.ringtones (cache with custom tone labels), dialdeck.dnd,
 *   dialdeck.checklist.hidden, dialdeck.forwarding (last forwarding action per line), and the sessionStorage
 *   number hand-off dialdeck.dial and the call-note drafts dialdeck.callnote.<callId>.
 *
 * A new key holding anything user-specific goes in USER_KEYS (or under a USER_PREFIXES prefix).
 */

export const userKey = (name: string, uid: number | string) => `dialdeck.${name}.${uid}`;

export const USER_KEYS = [
  "dialdeck.recents", // legacy single shared key (unowned: dropped, never migrated)
  "dialdeck.recentsSeen",
  "dialdeck.favorder",
  "dialdeck.profile",
  "dialdeck.intercom",
  "dialdeck.alertRing",
  "dialdeck.ringtones",
  "dialdeck.dnd",
  "dialdeck.checklist.hidden",
  "dialdeck.forwarding",
];
const USER_PREFIXES = ["dialdeck.recents."];
const USER_SESSION_KEYS = ["dialdeck.dial"];
const USER_SESSION_PREFIXES = ["dialdeck.callnote."];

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

/** Remove everything user-specific from this browser (sign-out, lost session). Device-wide preferences stay. */
export function clearUserData() {
  wipe(localStorage, USER_KEYS, USER_PREFIXES);
  wipe(sessionStorage, USER_SESSION_KEYS, USER_SESSION_PREFIXES);
}
