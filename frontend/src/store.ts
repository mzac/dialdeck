import { create } from "zustand";
import { onAuthLost } from "./lib/events";
import { api, type Favorite, type Profile, type Status, type User } from "./api";

export type Page = "phone" | "recents" | "profiles" | "more" | "users" | "status" | "diag";
const PAGES: Page[] = ["phone", "recents", "profiles", "more", "users", "status", "diag"];

/** The page in the URL hash (#recents …), so reloads and the back button keep your place. */
export function pageFromHash(): Page {
  const h = location.hash.replace(/^#\/?/, "") as Page;
  return PAGES.includes(h) ? h : "phone";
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

type Theme = "system" | "light" | "dark";

export function applyTheme(theme: Theme) {
  const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
}

type AppState = {
  user: User | null | undefined; // undefined = still loading
  page: Page;
  openNewProfile: boolean; // jump straight into the "add account" form
  profiles: Profile[];
  favorites: Favorite[];
  loadFavorites: () => Promise<void>;
  addFavorite: (name: string, number: string) => Promise<void>;
  removeFavorite: (id: number) => Promise<void>;
  authLost: boolean; // the login session expired; App signs out once any call in progress has ended
  dropSession: () => void;
  status: Status | null;
  activeProfileId: number | null;
  theme: Theme;
  recentsSeenAt: number; // missed calls newer than this are "unseen" (badge on the Recents tab)
  markRecentsSeen: () => void;
  setPage: (p: Page) => void;
  setUser: (u: User | null) => void;
  loadMe: () => Promise<void>;
  loadProfiles: () => Promise<Profile[]>;
  loadStatus: () => Promise<void>;
  setActiveProfile: (id: number | null) => void;
  setTheme: (t: Theme) => void;
  logout: () => Promise<void>;
};

export const useApp = create<AppState>((set, get) => ({
  user: undefined,
  page: pageFromHash(),
  openNewProfile: false,
  profiles: [],
  favorites: [],
  loadFavorites: async () => {
    try {
      set({ favorites: await api.get<Favorite[]>("/api/favorites") });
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
  status: null,
  activeProfileId: Number(safeGet("dialdeck.profile")) || null,
  theme: (safeGet("dialdeck.theme") as Theme) || "system",

  recentsSeenAt: Number(safeGet("dialdeck.recentsSeen")) || Date.now(),
  markRecentsSeen: () => {
    const now = Date.now();
    safeSet("dialdeck.recentsSeen", String(now));
    set({ recentsSeenAt: now });
  },

  setPage: (page) => {
    set({ page });
    if (location.hash !== `#${page}`) location.hash = page; // adds a history entry → back button works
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
    safeSet("dialdeck.profile", id ? String(id) : "");
    set({ activeProfileId: id });
  },

  setTheme: (theme) => {
    safeSet("dialdeck.theme", theme);
    applyTheme(theme);
    set({ theme });
  },

  logout: async () => {
    await api.post("/api/auth/logout").catch(() => {});
    history.replaceState(null, "", "#phone");
    set({ user: null, profiles: [], favorites: [], status: null, page: "phone", authLost: false });
  },

  authLost: false,
  dropSession: () => {
    history.replaceState(null, "", "#phone");
    set({ user: null, profiles: [], favorites: [], status: null, page: "phone", authLost: false });
  },
}));

// Session expired (a 401 from the API or the phone socket). Only flag it: App signs out right away,
// or once the current call ends (signing out tears down the phone and would hang up a live call).
onAuthLost(() => {
  if (useApp.getState().user) useApp.setState({ authLost: true });
});

// Back/forward buttons and manual hash edits move between pages.
window.addEventListener("hashchange", () => {
  const p = pageFromHash();
  if (p !== useApp.getState().page) useApp.setState({ page: p });
});
