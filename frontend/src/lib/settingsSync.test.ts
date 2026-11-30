import { describe, expect, it } from "vitest";
import { applyDoc, clearDeviceKeys, collect, decide, isSyncedKey, reconcile, SYNC_KEYS, type SyncKey } from "./settingsSync";

class Mem {
  m = new Map<string, string>();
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

describe("settings sync allowlist", () => {
  it("never lists device ids, audio choices, the app lock or auto-answer", () => {
    for (const k of SYNC_KEYS) {
      expect(k.name).not.toMatch(/\.dev\.|\.audio|lock|primed|ringvol|dnd|recents|callnote|\.dial$|intercom/i);
    }
  });

  it("collects only allowlisted keys", () => {
    const s = new Mem();
    s.setItem("dialdeck.theme", "dark");
    s.setItem("dialdeck.tabs.7", '["phone"]');
    s.setItem("dialdeck.tabs.8", '["x"]'); // another user's
    s.setItem("dialdeck.intercom.7", '{"mode":"all"}');
    s.setItem("dialdeck.dev.mic", "abc");
    s.setItem("dialdeck.audio", "{}");
    s.setItem("dialdeck.applock", "1");
    expect(collect(s, 7)).toEqual({ "dialdeck.theme": "dark", "dialdeck.tabs": '["phone"]' });
  });

  it("keeps device-only fields out and keeps the local value on apply", () => {
    const s = new Mem();
    s.setItem("dialdeck.ringstyle", JSON.stringify({ ringMode: "ring", ringHere: false }));
    expect(JSON.parse(collect(s, 1)["dialdeck.ringstyle"]!)).toEqual({ ringMode: "ring" });
    applyDoc(s, 1, { "dialdeck.ringstyle": JSON.stringify({ ringMode: "vibrate", ringHere: true }) });
    expect(JSON.parse(s.getItem("dialdeck.ringstyle")!)).toEqual({ ringMode: "vibrate", ringHere: false });
  });

  it("applies present keys only: per user keys under the user id, unknown keys ignored, nothing deleted", () => {
    const s = new Mem();
    s.setItem("dialdeck.haptics", "1");
    const changed = applyDoc(s, 3, {
      "dialdeck.theme": "light",
      "dialdeck.tabs": '["recents"]',
      "dialdeck.dev.mic": "evil",
      "dialdeck.audio": "{}",
      "dialdeck.intercom": "{}",
    });
    expect(s.getItem("dialdeck.theme")).toBe("light");
    expect(s.getItem("dialdeck.tabs.3")).toBe('["recents"]');
    expect(s.getItem("dialdeck.dev.mic")).toBeNull();
    expect(s.getItem("dialdeck.audio")).toBeNull();
    expect(s.getItem("dialdeck.intercom.3")).toBeNull();
    expect(s.getItem("dialdeck.haptics")).toBe("1"); // missing remotely: kept
    expect(changed.sort()).toEqual(["dialdeck.tabs", "dialdeck.theme"]);
  });

  it("is extendable with one line", () => {
    const keys: SyncKey[] = [...SYNC_KEYS, { name: "dialdeck.extra" }];
    const s = new Mem();
    s.setItem("dialdeck.extra", "x");
    expect(collect(s, 1, keys)).toEqual({ "dialdeck.extra": "x" });
    expect(collect(s, 1)).toEqual({});
  });

  it("recognises synced storage keys", () => {
    expect(isSyncedKey("dialdeck.theme", 1)).toBe(true);
    expect(isSyncedKey("dialdeck.tabs.1", 1)).toBe(true);
    expect(isSyncedKey("dialdeck.tabs.2", 1)).toBe(false);
    expect(isSyncedKey("dialdeck.intercom.1", 1)).toBe(false);
    expect(isSyncedKey("dialdeck.dev.mic", 1)).toBe(false);
    expect(isSyncedKey("dialdeck.theme", null)).toBe(false);
  });

  it("decides what sign-in does", () => {
    const base = { seenAt: 5, remoteAt: 5, dirty: false, localHasData: true, ownerChanged: false };
    expect(decide({ ...base, remoteAt: 9 })).toBe("pull");
    expect(decide({ ...base, dirty: true })).toBe("push");
    expect(decide(base)).toBe("none");
    expect(decide({ ...base, seenAt: 0, remoteAt: 0 })).toBe("push"); // never synced, server empty
    expect(decide({ ...base, seenAt: 0, remoteAt: 0, localHasData: false })).toBe("none");
    expect(decide({ ...base, ownerChanged: true, dirty: true })).toBe("pull");
  });
});

describe("shared browser: no bleed between users", () => {
  it("B with an empty server copy gets defaults and does not push A's device-wide values", () => {
    const s = new Mem();
    s.setItem("dialdeck.sync.owner", "1");
    s.setItem("dialdeck.theme", "dark"); // A's
    s.setItem("dialdeck.tabs.1", '["a"]'); // A's per-user key: keyed by A, untouched
    const r = reconcile(s, 2, { data: {}, updated_at: 0 });
    expect(r.action).toBe("pull"); // a pull of nothing: no push of A values
    expect(s.getItem("dialdeck.theme")).toBeNull();
    expect(s.getItem("dialdeck.tabs.1")).toBe('["a"]');
    expect(s.getItem("dialdeck.sync.owner")).toBe("2");
    expect(collect(s, 2)).toEqual({});
  });

  it("A signing back in after B pulls A's own copy even when A's stamp looks current", () => {
    const s = new Mem();
    s.setItem("dialdeck.sync.owner", "2");
    s.setItem("dialdeck.theme", "light"); // B's
    s.setItem("dialdeck.sync.seen.1", "100"); // A's last-seen stamp equals the server's
    const r = reconcile(s, 1, { data: { "dialdeck.theme": "dark" }, updated_at: 100 });
    expect(r.action).toBe("pull");
    expect(s.getItem("dialdeck.theme")).toBe("dark");
    expect(s.getItem("dialdeck.sync.owner")).toBe("1");
  });

  it("B's pull replaces A's device-wide keys that B's copy lacks", () => {
    const s = new Mem();
    s.setItem("dialdeck.sync.owner", "1");
    s.setItem("dialdeck.theme", "dark");
    s.setItem("dialdeck.haptics", "0");
    reconcile(s, 2, { data: { "dialdeck.theme": "light" }, updated_at: 50 });
    expect(s.getItem("dialdeck.theme")).toBe("light");
    expect(s.getItem("dialdeck.haptics")).toBeNull();
  });

  it("the same person keeps unsent changes and pushes them", () => {
    const s = new Mem();
    s.setItem("dialdeck.sync.owner", "1");
    s.setItem("dialdeck.sync.seen.1", "100");
    s.setItem("dialdeck.sync.dirty.1", "1");
    s.setItem("dialdeck.theme", "dark");
    expect(reconcile(s, 1, { data: { "dialdeck.theme": "light" }, updated_at: 100 }).action).toBe("push");
    expect(s.getItem("dialdeck.theme")).toBe("dark");
  });

  it("clearDeviceKeys leaves per-user keys alone", () => {
    const s = new Mem();
    s.setItem("dialdeck.theme", "dark");
    s.setItem("dialdeck.tabs.1", "x");
    expect(clearDeviceKeys(s)).toEqual(["dialdeck.theme"]);
    expect(s.getItem("dialdeck.tabs.1")).toBe("x");
  });
});
