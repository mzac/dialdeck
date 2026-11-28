import { beforeEach, describe, expect, it } from "vitest";
import { callerMatches } from "./phoneFormat";
import { clearUserData, userKey } from "./storage";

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

describe("clearUserData", () => {
  beforeEach(() => {
    g.localStorage = new MemStorage();
    g.sessionStorage = new MemStorage();
  });

  it("wipes user data (including per-user recents) and keeps device preferences", () => {
    const user = [userKey("recents", 1), userKey("recents", 2), "dialdeck.recents", "dialdeck.intercom", "dialdeck.alertRing", "dialdeck.ringtones", "dialdeck.profile", "dialdeck.dnd"];
    for (const k of user) localStorage.setItem(k, "x");
    for (const k of ["dialdeck.theme", "dialdeck.dev.mic", "dialdeck.ringvol", "dialdeck.region"]) localStorage.setItem(k, "keep");
    sessionStorage.setItem("dialdeck.dial", "5551234");
    clearUserData();
    expect(localStorage.length).toBe(4);
    expect(localStorage.getItem("dialdeck.theme")).toBe("keep");
    expect(sessionStorage.length).toBe(0);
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
