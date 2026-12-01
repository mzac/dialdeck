/**
 * App lock (#195): a privacy screen for a shared device. Opt-in per device and per user, locks after 1/5/15 minutes
 * hidden or idle. State lives in `dialdeck.applock.<uid>` (per-user storage; on the server's sync deny list, so it NEVER
 * syncs between devices). It is NOT a security boundary: the session cookie stays valid, see components/settings/AppLockSection.
 *
 * Locked state survives a reload: `locked` is persisted, and `lastActive` lets a fresh page load lock itself when the
 * app was closed for longer than the timeout. While a call is up the idle timer does not run (the controls stay usable).
 */
import { useLayoutEffect } from "react";
import { create } from "zustand";
import { storageUser, uget, uset } from "./storage";

export const LOCK_AFTER_MINUTES = [1, 5, 15] as const;
export type LockAfter = (typeof LOCK_AFTER_MINUTES)[number];
export type LockCfg = { on: boolean; after: LockAfter; locked: boolean; lastActive: number };
export const DEFAULT_LOCK: LockCfg = { on: false, after: 5, locked: false, lastActive: 0 };
const NAME = "applock";

export function normalizeLock(raw: unknown, now = Date.now()): LockCfg {
  const r = (raw && typeof raw === "object" ? raw : {}) as Partial<Record<keyof LockCfg, unknown>>;
  const after = LOCK_AFTER_MINUTES.includes(r.after as LockAfter) ? (r.after as LockAfter) : 5;
  const on = r.on === true;
  const lastActive = typeof r.lastActive === "number" && r.lastActive > 0 && r.lastActive <= now + 60_000 ? r.lastActive : now;
  return { on, after, locked: on && r.locked === true, lastActive };
}

/** Should the lock close now? Never while a call is up, never when it is off or already locked. */
export function shouldLock(cfg: LockCfg, now: number, inCall: boolean): boolean {
  return cfg.on && !cfg.locked && !inCall && now - cfg.lastActive >= cfg.after * 60_000;
}

type LockState = { cfg: LockCfg; ready: boolean };
export const useAppLock = create<LockState>(() => ({ cfg: DEFAULT_LOCK, ready: false }));

function save(cfg: LockCfg) {
  useAppLock.setState({ cfg });
  uset(NAME, cfg.on ? JSON.stringify(cfg) : null);
}

/** Read the stored setting for the signed-in user (and lock at once when the app sat closed past the timeout). */
export function loadLock(now = Date.now()) {
  let raw: unknown = null;
  try {
    raw = JSON.parse(uget(NAME) || "null");
  } catch {
    /* unreadable: treated as off */
  }
  const cfg = normalizeLock(raw, now);
  const closedTooLong = cfg.on && !cfg.locked && cfg.lastActive > 0 && now - cfg.lastActive >= cfg.after * 60_000;
  useAppLock.setState({ cfg: closedTooLong ? { ...cfg, locked: true } : cfg, ready: true });
  if (closedTooLong) uset(NAME, JSON.stringify({ ...cfg, locked: true }));
}

export const isAppLocked = (): boolean => {
  const { cfg } = useAppLock.getState();
  return cfg.on && cfg.locked;
};

export function lockNow() {
  const { cfg } = useAppLock.getState();
  if (cfg.on) save({ ...cfg, locked: true });
}

/** Called after the PIN / password / passkey check succeeded. */
export function unlock() {
  const { cfg } = useAppLock.getState();
  save({ ...cfg, locked: false, lastActive: Date.now() });
}

export function configureLock(patch: Partial<Pick<LockCfg, "on" | "after">>) {
  const { cfg } = useAppLock.getState();
  save({ ...cfg, ...patch, locked: false, lastActive: Date.now() });
}

function touch() {
  const { cfg } = useAppLock.getState();
  if (!cfg.on || cfg.locked) return;
  const now = Date.now();
  if (now - cfg.lastActive < 5000) return; // activity is written at most every 5 s
  save({ ...cfg, lastActive: now });
}

/** Mount once while signed in (Layout): loads the setting, tracks idle / hidden time, locks when due. */
export function useAppLockWatch(uid: number | undefined, inCall: () => boolean) {
  useLayoutEffect(() => {
    // before the first paint: no content frame ahead of the lock
    if (uid === undefined || storageUser() !== uid) return;
    loadLock();
    const check = () => {
      const { cfg } = useAppLock.getState();
      if (shouldLock(cfg, Date.now(), inCall())) lockNow();
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") check(); // coming back after a long time away locks BEFORE touch() refreshes it
      else {
        const { cfg } = useAppLock.getState();
        if (cfg.on && !cfg.locked) save({ ...cfg, lastActive: Date.now() }); // hidden: the clock starts now
      }
    };
    const onActivity = (e: Event) => {
      const { cfg } = useAppLock.getState();
      if (shouldLock(cfg, Date.now(), inCall())) {
        // the timer had not fired yet (a throttled background tab): lock now and swallow this tap, so it can't hit the page
        e.stopPropagation();
        e.preventDefault();
        lockNow();
        return;
      }
      touch();
    };
    const events = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
    for (const e of events) window.addEventListener(e, onActivity, { passive: true, capture: true });
    document.addEventListener("visibilitychange", onVisible);
    // another tab of this browser writes the same key: never let it overwrite `locked: true` with a stale unlocked copy
    const onStorage = (e: StorageEvent) => {
      if (e.key === null || !e.key.startsWith("dialdeck.applock.")) return;
      const mine = useAppLock.getState().cfg;
      const raw = (() => {
        try {
          return JSON.parse(uget(NAME) || "null");
        } catch {
          return null;
        }
      })();
      const theirs = normalizeLock(raw);
      if (mine.locked && mine.on && !theirs.locked) save(mine); // keep the lock, write it back
      else useAppLock.setState({ cfg: theirs }); // otherwise follow (the other tab locked, or changed the setting)
    };
    window.addEventListener("storage", onStorage);
    const t = window.setInterval(check, 10_000);
    return () => {
      for (const e of events) window.removeEventListener(e, onActivity, { capture: true });
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("storage", onStorage);
      clearInterval(t);
    };
  }, [uid]); // eslint-disable-line react-hooks/exhaustive-deps
}

// E2E / debug hook: `window.appLock.lockNow()` shows the lock without waiting for the timer.
if (typeof window !== "undefined") (window as unknown as { appLock?: { lockNow: () => void } }).appLock = { lockNow };
