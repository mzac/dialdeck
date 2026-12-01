import { currentPushEndpoint, unsubscribeThisDevice } from "./lib/push";
import { syncOnSignIn } from "./lib/settingsSync";
import { applyAppearance } from "./lib/theme";
import { create } from "zustand";
import { useContacts } from "./lib/contactsStore";
import { onAuthLost } from "./lib/events";
import { adoptLegacyKeys, clearLegacyKeys, clearUserData, setStorageUser, uget, uset } from "./lib/storage";
import { api, type Favorite, type Profile, type Status, type User } from "./api";

export type Page = "phone" | "recents" | "contacts" | "profiles" | "settings" | "users" | "status" | "diag" | "adminsettings" | "logs" | "directory" | "features" | "calldetail" | "account" | "adminboard";
const PAGES: Page[] = ["phone", "recents", "contacts", "profiles", "settings", "users", "status", "diag", "adminsettings", "logs", "directory", "features", "calldetail", "account", "adminboard"];

/** The page in the URL hash (#recents …), so reloads and the back button keep your place. */
export function pageFromHash(): Page {
  const raw = location.hash.replace(/^#\/?/, "").split("/")[0] ?? "";
  if (raw === "more") {
    // The Settings tab used to be called More: keep old bookmarks and shortcuts working.
    history.replaceState(null, "", "#settings");
    return "settings";
  }
  const h = raw as Page;
  return PAGES.includes(h) ? h : "phone";
}

/** The Settings sub-page in the URL hash (#settings/appearance), or null for the Settings menu. */
export function subFromHash(): string | null {
  const m = /^#\/?settings\/([a-z0-9-]+)$/.exec(location.hash);
  return m ? m[1]! : null;
}

const safeGet = (k: string) => {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
};
const safeSet = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* private mode */
  }
};

const ORDER_KEY = "favorder"; // per-user setting (lib/storage.ts)
/** Fallback when the server can't store the order: sort by the order saved in this browser. */
function applyLocalOrder(list: Favorite[]): Favorite[] {
  try {
    const ids: number[] = JSON.parse(uget(ORDER_KEY) || "[]");
    if (!ids.length) return list;
    const rank = (f: Favorite) => (ids.includes(f.id) ? ids.indexOf(f.id) : ids.length);
    return [...list].sort((a, b) => rank(a) - rank(b));
  } catch {
    return list;
  }
}

export type Theme = "system" | "light" | "dark" | "amoled";

/** N1: lib/theme.ts owns appearance (mode, accent, contrast, density); it re-reads storage. */
export function applyTheme(_theme?: Theme) {
  applyAppearance();
}

type AppState = {
  user: User | null | undefined; // undefined = still loading
  page: Page;
  settingsSub: string | null; // open Settings sub-page (hash #settings/<id>); null = the menu
  openSub: (id: string) => void;
  fromSub: string | null; // the Settings group a full page was opened from (its Back returns there)
  backToSettings: () => void;
  prevPage: Page | null; // the page we came from (Diagnostics: Back returns there)
  openNewProfile: boolean; // jump straight into the "add account" form
  profiles: Profile[];
  favorites: Favorite[];
  loadFavorites: () => Promise<void>;
  addFavorite: (name: string, number: string) => Promise<void>;
  removeFavorite: (id: number) => Promise<void>;
  updateFavorite: (id: number, name: string, number: string) => Promise<void>;
  moveFavorite: (id: number, delta: -1 | 1) => Promise<void>;
  authLost: boolean; // the login session expired; App signs out once any call in progress has ended
  dropSession: () => void;
  status: Status | null;
  activeProfileId: number | null;
  theme: Theme;
  recentsSeenAt: number; // missed calls newer than this are "unseen" (badge on the Recents tab)
  markRecentsSeen: () => void;
  setPage: (p: Page) => void;
  callDetail: { number: string; name?: string } | null; // the number whose call history the "calldetail" page shows
  openCallDetail: (number: string, name?: string) => void;
  setUser: (u: User | null) => void;
  loadMe: () => Promise<void>;
  loadProfiles: () => Promise<Profile[]>;
  loadStatus: () => Promise<void>;
  setActiveProfile: (id: number | null) => void;
  setTheme: (t: Theme) => void;
  logout: () => Promise<void>;
};

/** Sign-out state reset shared by logout and dropSession: UI state, stored user data (lib/storage.ts), history. */
function wipeUser(set: (p: Partial<AppState>) => void, explicit: boolean) {
  history.replaceState(null, "", "#phone");
  useContacts.getState().reset();
  // Sign out removes this person's call history and hand-offs; a lost session removes nothing of theirs (lib/storage.ts).
  if (explicit) clearUserData();
  else clearLegacyKeys();
  set({ user: null, profiles: [], favorites: [], status: null, page: "phone", authLost: false, activeProfileId: null, recentsSeenAt: Date.now() });
}

export const useApp = create<AppState>((set, get) => ({
  user: undefined,
  page: pageFromHash(),
  prevPage: null,
  settingsSub: subFromHash(),
  fromSub: null,
  openNewProfile: false,
  profiles: [],
  favorites: [],
  loadFavorites: async () => {
    try {
      set({ favorites: applyLocalOrder(await api.get<Favorite[]>("/api/favorites")) });
    } catch {
      /* ignore */
    }
  },
  addFavorite: async (name, number) => {
    await api.post("/api/favorites", { name, number });
    await get().loadFavorites();
  },
  removeFavorite: async (id) => {
    await api.del(`/api/favorites/${id}`);
    await get().loadFavorites();
  },
  updateFavorite: async (id, name, number) => {
    await api.put(`/api/favorites/${id}`, { name, number });
    await get().loadFavorites();
  },
  moveFavorite: async (id, delta) => {
    const list = [...get().favorites];
    const i = list.findIndex((f) => f.id === id);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j]!, list[i]!];
    set({ favorites: list });
    const ids = list.map((f) => f.id);
    try {
      await api.put("/api/favorites/order", { ids });
      uset(ORDER_KEY, "");
    } catch {
      uset(ORDER_KEY, JSON.stringify(ids)); // server has no reorder endpoint (yet): keep the order in this browser
    }
  },
  status: null,
  activeProfileId: null, // restored from the per-user setting once the user is known (subscription below)
  theme: (safeGet("dialdeck.theme") as Theme) || "system",

  recentsSeenAt: Date.now(),
  markRecentsSeen: () => {
    const now = Date.now();
    uset("recentsSeen", String(now));
    set({ recentsSeenAt: now });
  },

  setPage: (page) => {
    set({ prevPage: get().page, page, settingsSub: null, fromSub: get().page === "settings" ? get().settingsSub : null });
    if (location.hash !== `#${page}`) location.hash = page; // adds a history entry → back button works
  },
  backToSettings: () => {
    const sub = get().fromSub;
    if (sub) get().openSub(sub);
    else get().setPage("settings");
  },
  openSub: (id) => {
    set({ prevPage: get().page, page: "settings", settingsSub: id });
    location.hash = `settings/${id}`;
  },
  callDetail: null,
  openCallDetail: (number, name) => {
    set({ callDetail: { number, name } });
    get().setPage("calldetail");
  },
  setUser: (user) => set({ user }),

  loadMe: async () => {
    try {
      set({ user: await api.get<User>("/api/auth/me") });
    } catch {
      set({ user: null });
    }
  },

  loadProfiles: async () => {
    const profiles = await api.get<Profile[]>("/api/profiles");
    const { activeProfileId } = get();
    const usable = profiles.filter((p) => p.is_enabled);
    let active = usable.find((p) => p.id === activeProfileId)?.id ?? null;
    if (active === null) active = (usable.find((p) => p.is_default) ?? usable[0])?.id ?? null;
    set({ profiles });
    if (active !== activeProfileId) get().setActiveProfile(active);
    return profiles;
  },

  loadStatus: async () => {
    try {
      set({ status: await api.get<Status>("/api/status") });
    } catch {
      /* ignore */
    }
  },

  setActiveProfile: (id) => {
    uset("profile", id ? String(id) : "");
    set({ activeProfileId: id });
  },

  setTheme: (theme) => {
    safeSet("dialdeck.theme", theme);
    applyTheme(theme);
    set({ theme });
  },

  logout: async () => {
    const push_endpoint = await currentPushEndpoint();
    await api.post("/api/auth/logout", { push_endpoint }).catch(() => {});
    // Drop this browser's push subscription too: it must not ring for the next person who signs in here.
    await unsubscribeThisDevice().catch(() => {});
    wipeUser(set, true);
  },

  authLost: false,
  dropSession: () => {
    // The session is gone server-side, so the push subscription is useless (and would ring for the next user).
    void unsubscribeThisDevice().catch(() => {});
    wipeUser(set, false);
  },
}));

// Follow the signed-in user: per-user settings are read and written under their id (lib/storage.ts).
useApp.subscribe((s, prev) => {
  const id = s.user?.id ?? null;
  if (id === (prev.user?.id ?? null)) return;
  setStorageUser(id);
  if (id === null) return;
  adoptLegacyKeys(id);
  void syncOnSignIn(); // P1: settings sync (after the per-user storage is bound)
  useApp.setState({ activeProfileId: Number(uget("profile")) || null, recentsSeenAt: Number(uget("recentsSeen")) || Date.now() });
});

// Session expired (a 401 from the API or the phone socket). Only flag it: App signs out right away,
// or once the current call ends (signing out tears down the phone and would hang up a live call).
onAuthLost(() => {
  if (useApp.getState().user) useApp.setState({ authLost: true });
});

// Back/forward buttons and manual hash edits move between pages.
window.addEventListener("hashchange", () => {
  const p = pageFromHash();
  const sub = p === "settings" ? subFromHash() : null;
  const cur = useApp.getState();
  if (p !== cur.page || sub !== cur.settingsSub) useApp.setState({ prevPage: cur.page, page: p, settingsSub: sub });
});
