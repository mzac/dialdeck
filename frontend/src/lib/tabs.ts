import { useSyncExternalStore } from "react";
import { uget, uset } from "./storage";

/** The tabs in the bar, in the default order. Phone and Settings are always shown; the rest can be hidden (#156). */
export const TAB_PAGES = ["phone", "recents", "contacts", "profiles", "settings"] as const;
export type TabPage = (typeof TAB_PAGES)[number];
export const REQUIRED_TABS: TabPage[] = ["phone", "settings"];
const NAME = "tabs"; // per-user setting (uget/uset); the P1 batch syncs it to the server

export type TabPrefs = { first: TabPage; hidden: TabPage[]; order: TabPage[] };
export const DEFAULT_TABS: TabPrefs = { first: "phone", hidden: [], order: [...TAB_PAGES] };

const isTab = (v: unknown): v is TabPage => TAB_PAGES.includes(v as TabPage);

/** Clean whatever was stored: unknown tabs dropped, required tabs never hidden, the first tab always visible. */
export function normalizeTabs(raw: unknown): TabPrefs {
  const r = (raw && typeof raw === "object" ? raw : {}) as Partial<Record<keyof TabPrefs, unknown>>;
  const order: TabPage[] = [];
  for (const p of Array.isArray(r.order) ? r.order : []) if (isTab(p) && !order.includes(p)) order.push(p);
  for (const p of TAB_PAGES) if (!order.includes(p)) order.push(p);
  const hidden = (Array.isArray(r.hidden) ? r.hidden : []).filter((p): p is TabPage => isTab(p) && !REQUIRED_TABS.includes(p));
  const first = isTab(r.first) && !hidden.includes(r.first) ? r.first : "phone";
  return { first, hidden: [...new Set(hidden)], order };
}

export function readTabs(): TabPrefs {
  try {
    return normalizeTabs(JSON.parse(uget(NAME) || "null"));
  } catch {
    return DEFAULT_TABS;
  }
}

const listeners = new Set<() => void>();
let cache: { raw: string | null; value: TabPrefs } | null = null;
function snapshot(): TabPrefs {
  const raw = uget(NAME);
  if (!cache || cache.raw !== raw) cache = { raw, value: readTabs() };
  return cache.value;
}

export function writeTabs(next: TabPrefs) {
  const n = normalizeTabs(next);
  const isDefault = JSON.stringify(n) === JSON.stringify(DEFAULT_TABS);
  uset(NAME, isDefault ? null : JSON.stringify(n));
  listeners.forEach((l) => l());
}

export function useTabs(): TabPrefs {
  return useSyncExternalStore((cb) => {
    listeners.add(cb);
    window.addEventListener("storage", cb);
    return () => {
      listeners.delete(cb);
      window.removeEventListener("storage", cb);
    };
  }, snapshot);
}

/** Tabs to show, in order. Accounts stays visible while the user has no account, or they could not set one up. */
export function visibleTabs(p: TabPrefs, hasProfiles: boolean): TabPage[] {
  return p.order.filter((t) => !p.hidden.includes(t) || (t === "profiles" && !hasProfiles));
}

/** Key tones on the dial pad (#147): a device-wide preference, on by default. */
const TONES_KEY = "dialdeck.keytones";
export const keyTonesOn = (): boolean => {
  try {
    return localStorage.getItem(TONES_KEY) !== "0";
  } catch {
    return true;
  }
};
export const setKeyTones = (on: boolean) => {
  try {
    localStorage.setItem(TONES_KEY, on ? "1" : "0");
  } catch {
    /* storage blocked */
  }
};
