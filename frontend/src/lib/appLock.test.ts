import { beforeEach, describe, expect, it } from "vitest";
import { configureLock, DEFAULT_LOCK, isAppLocked, loadLock, lockNow, normalizeLock, shouldLock, unlock, useAppLock } from "./appLock";
import { setStorageUser, uget } from "./storage";

class Mem {
  m = new Map<string, string>();
  get length() {
    return this.m.size;
  }
  key(i: number) {
    return [...this.m.keys()][i] ?? null;
  }
  getItem(k: string) {
    return this.m.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.m.set(k, v);
  }
  removeItem(k: string) {
    this.m.delete(k);
  }
}
const g = globalThis as unknown as { localStorage: Mem };

describe("shouldLock", () => {
  const cfg = { ...DEFAULT_LOCK, on: true, after: 5 as const, lastActive: 1_000_000 };
  it("locks only after the idle time", () => {
    expect(shouldLock(cfg, 1_000_000 + 4 * 60_000, false)).toBe(false);
    expect(shouldLock(cfg, 1_000_000 + 5 * 60_000, false)).toBe(true);
  });
  it("never while off, already locked, or on a call", () => {
    const late = 1_000_000 + 60 * 60_000;
    expect(shouldLock({ ...cfg, on: false }, late, false)).toBe(false);
    expect(shouldLock({ ...cfg, locked: true }, late, false)).toBe(false);
    expect(shouldLock(cfg, late, true)).toBe(false);
  });
});

describe("normalizeLock", () => {
  it("cleans bad input", () => {
    expect(normalizeLock("x", 10).on).toBe(false);
    expect(normalizeLock({ on: true, after: 7 }, 10).after).toBe(5);
    expect(normalizeLock({ on: false, locked: true }, 10).locked).toBe(false); // off can't be locked
  });
});

describe("persisted lock", () => {
  beforeEach(() => {
    g.localStorage = new Mem();
    setStorageUser(7);
    useAppLock.setState({ cfg: DEFAULT_LOCK, ready: false });
  });
  it("lock survives a reload and stays per user", () => {
    configureLock({ on: true, after: 1 });
    lockNow();
    expect(isAppLocked()).toBe(true);
    useAppLock.setState({ cfg: DEFAULT_LOCK }); // a reload: memory gone, storage stays
    loadLock();
    expect(isAppLocked()).toBe(true);
    setStorageUser(8);
    useAppLock.setState({ cfg: DEFAULT_LOCK });
    loadLock();
    expect(isAppLocked()).toBe(false); // another user on the same device is not locked by it
    setStorageUser(7);
    loadLock();
    unlock();
    expect(isAppLocked()).toBe(false);
  });
  it("a page opened after the app sat closed past the timeout starts locked", () => {
    configureLock({ on: true, after: 1 });
    const stored = JSON.parse(uget("applock")!);
    g.localStorage.setItem("dialdeck.applock.7", JSON.stringify({ ...stored, lastActive: Date.now() - 2 * 60_000 }));
    useAppLock.setState({ cfg: DEFAULT_LOCK });
    loadLock();
    expect(isAppLocked()).toBe(true);
  });
  it("turning it off forgets the setting", () => {
    configureLock({ on: true });
    configureLock({ on: false });
    expect(uget("applock")).toBeNull();
  });
});
