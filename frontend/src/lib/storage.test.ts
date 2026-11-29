import { beforeEach, describe, expect, it } from "vitest";
import { callerMatches } from "./phoneFormat";
import { adoptLegacyKeys, clearLegacyKeys, clearUserData, setStorageUser, uget, uset, userKey } from "./storage";

class MemStorage {
  private m = new Map<string, string>();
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

const g = globalThis as unknown as { localStorage: MemStorage; sessionStorage: MemStorage };

describe("per-user storage", () => {
  beforeEach(() => {
    g.localStorage = new MemStorage();
    g.sessionStorage = new MemStorage();
    setStorageUser(null);
  });

  it("keeps settings per user and does nothing while nobody is signed in", () => {
    uset("intercom", "x");
    expect(localStorage.length).toBe(0);
    expect(uget("intercom")).toBeNull();
    setStorageUser(1);
    uset("intercom", "mine");
    setStorageUser(2);
    expect(uget("intercom")).toBeNull();
    uset("intercom", "theirs");
    setStorageUser(1);
    expect(uget("intercom")).toBe("mine");
    expect(localStorage.getItem(userKey("intercom", 2))).toBe("theirs");
  });

  it("an explicit sign-out wipes only that user's recents and the hand-offs; settings and device prefs stay", () => {
    setStorageUser(1);
    for (const k of [userKey("recents", 1), userKey("recents", 2), userKey("dnd", 1), userKey("intercom", 1), userKey("alertRing", 1)]) localStorage.setItem(k, "x");
    for (const k of ["dialdeck.theme", "dialdeck.dev.mic"]) localStorage.setItem(k, "keep");
    sessionStorage.setItem("dialdeck.dial", "5551234");
    sessionStorage.setItem("dialdeck.callnote.abc", "draft");
    clearUserData();
    expect(localStorage.getItem(userKey("recents", 1))).toBeNull();
    expect(localStorage.getItem(userKey("recents", 2))).toBe("x"); // someone else's history is not ours to touch
    for (const n of ["dnd", "intercom", "alertRing"]) expect(localStorage.getItem(userKey(n, 1))).toBe("x");
    expect(localStorage.getItem("dialdeck.theme")).toBe("keep");
    expect(sessionStorage.length).toBe(0);
  });

  it("a lost session removes nothing but unowned legacy keys", () => {
    setStorageUser(1);
    for (const k of [userKey("recents", 1), userKey("dnd", 1), "dialdeck.intercom", "dialdeck.recents"]) localStorage.setItem(k, "x");
    sessionStorage.setItem("dialdeck.dial", "5551234");
    clearLegacyKeys();
    expect(localStorage.length).toBe(2);
    expect(localStorage.getItem(userKey("recents", 1))).toBe("x");
    expect(localStorage.getItem(userKey("dnd", 1))).toBe("x");
    expect(sessionStorage.length).toBe(1);
  });

  it("moves values written under the old shared keys to the first user who signs in", () => {
    localStorage.setItem("dialdeck.intercom", "old");
    localStorage.setItem("dialdeck.dnd", "1");
    localStorage.setItem("dialdeck.recents", "[]");
    localStorage.setItem(userKey("dnd", 7), "0"); // already has its own: not overwritten
    adoptLegacyKeys(7);
    expect(localStorage.getItem(userKey("intercom", 7))).toBe("old");
    expect(localStorage.getItem(userKey("dnd", 7))).toBe("0");
    expect(localStorage.getItem("dialdeck.intercom")).toBeNull();
    expect(localStorage.getItem("dialdeck.dnd")).toBeNull();
    expect(localStorage.getItem("dialdeck.recents")).toBeNull(); // the shared history is never adopted
  });
});

describe("callerMatches", () => {
  it("restricts to the notified caller, ignoring formatting", () => {
    expect(callerMatches(undefined, "anything")).toBe(true);
    expect(callerMatches("+1 (555) 123", "+1555123")).toBe(true);
    expect(callerMatches("5551", "5552")).toBe(false);
    expect(callerMatches("", "5552")).toBe(false);
    expect(callerMatches("", undefined)).toBe(true);
  });
});
