/**
 * Simple mode, kiosk and guest (M3). Two sources decide what the UI shows:
 *  - the SERVER mode (`GET /api/me/mode`): normal | simple | kiosk | guest. kiosk and guest are enforced by the server
 *    too (writes are refused), simple is only a different layout the user (or an admin) chose.
 *  - the KIOSK DEVICE flag (`dialdeck.kiosk`, device-wide, never synced): this browser shows the kiosk home for the
 *    signed-in user who started it, whatever the server mode is. It is a UI lock; the account keeps its normal rights.
 */
import { useEffect } from "react";
import { create } from "zustand";
import { api } from "../api";
import { storageUser } from "./storage";

export type Mode = "normal" | "simple" | "kiosk" | "guest";
export type ServerMode = { mode: Mode; locked: boolean; expires_at: string | null; applock_set: boolean };

const KIOSK_KEY = "dialdeck.kiosk"; // device-wide; a JSON {uid}. In the sync deny list (backend/accountio.py).

function readKiosk(): number | null {
  try {
    const v = JSON.parse(localStorage.getItem(KIOSK_KEY) || "null") as { uid?: unknown } | null;
    return typeof v?.uid === "number" ? v.uid : null;
  } catch {
    return null;
  }
}

/** Does this browser run kiosk mode for this user? */
export function deviceKioskFor(uid: number | null): boolean {
  return uid !== null && readKiosk() === uid;
}

/** The mode the UI shows. Kiosk (either source) and guest beat simple; the device flag only counts for its own user. */
export function effectiveMode(server: ServerMode | null, deviceKiosk: boolean): Mode {
  if (server?.mode === "kiosk" || server?.mode === "guest") return server.mode;
  if (deviceKiosk) return "kiosk";
  return server?.mode === "simple" ? "simple" : "normal";
}

/** Pages a mode may show. Simple can reach Settings once its PIN gate was passed (`settingsUnlocked`). */
export function allowedPages(mode: Mode, settingsUnlocked: boolean): string[] | null {
  if (mode === "kiosk" || mode === "guest") return ["phone"];
  if (mode === "simple" && !settingsUnlocked) return ["phone", "recents", "contacts"];
  return null; // everything
}

type ModeState = {
  loaded: boolean;
  server: ServerMode | null;
  deviceKiosk: boolean;
  settingsUnlocked: boolean; // simple mode: Settings was opened with the PIN (this page load only)
};

export const useModeStore = create<ModeState>(() => ({ loaded: false, server: null, deviceKiosk: false, settingsUnlocked: false }));

export async function loadMode(): Promise<void> {
  try {
    const server = await api.get<ServerMode>("/api/me/mode");
    useModeStore.setState({ server, loaded: true, deviceKiosk: deviceKioskFor(storageUser()) });
  } catch {
    // an older server: stay in normal mode (the kiosk device flag still works)
    useModeStore.setState({ loaded: true, deviceKiosk: deviceKioskFor(storageUser()) });
  }
}

export async function setSelfMode(mode: "normal" | "simple"): Promise<void> {
  const server = await api.put<ServerMode>("/api/me/mode", { mode });
  useModeStore.setState({ server, settingsUnlocked: false });
}

export function setDeviceKiosk(on: boolean): void {
  const uid = storageUser();
  try {
    if (on && uid !== null) localStorage.setItem(KIOSK_KEY, JSON.stringify({ uid }));
    else localStorage.removeItem(KIOSK_KEY);
  } catch {
    /* storage blocked: the flag lasts until reload */
  }
  useModeStore.setState({ deviceKiosk: on && uid !== null });
}

export function useMode(): Mode {
  return useModeStore((s) => effectiveMode(s.server, s.deviceKiosk));
}

/** Load the mode once signed in and keep it fresh (a guest's expiry, an admin changing the mode). */
export function useModeSync(uid: number | undefined) {
  useEffect(() => {
    if (uid === undefined) return;
    useModeStore.setState({ loaded: false, settingsUnlocked: false });
    void loadMode();
    const refresh = () => void loadMode();
    const t = window.setInterval(refresh, 60_000);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(t);
      window.removeEventListener("focus", refresh);
    };
  }, [uid]);
}

/** Keep the screen on (kiosk). Re-acquired when the tab becomes visible again. Returns the release function. */
export function keepAwake(): () => void {
  type Sentinel = { release: () => Promise<void> };
  const wl = (navigator as unknown as { wakeLock?: { request: (t: "screen") => Promise<Sentinel> } }).wakeLock;
  if (!wl) return () => {};
  let sentinel: Sentinel | null = null;
  let stopped = false;
  const acquire = async () => {
    if (stopped || sentinel || document.visibilityState !== "visible") return;
    try {
      sentinel = await wl.request("screen");
      if (stopped) void sentinel.release().catch(() => {});
    } catch {
      sentinel = null;
    }
  };
  const onVis = () => {
    if (document.visibilityState !== "visible") sentinel = null; // the browser released it
    else void acquire();
  };
  document.addEventListener("visibilitychange", onVis);
  void acquire();
  return () => {
    stopped = true;
    document.removeEventListener("visibilitychange", onVis);
    void sentinel?.release().catch(() => {});
    sentinel = null;
  };
}
