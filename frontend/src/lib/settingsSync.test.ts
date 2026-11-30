import { describe, expect, it } from "vitest";
import { applyDoc, collect, decide, isSyncedKey, SYNC_KEYS, type SyncKey } from "./settingsSync";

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
  it("never lists device ids, audio choices or the app lock", () => {
    for (const k of SYNC_KEYS) {
      expect(k.name).not.toMatch(/\.dev\.|\.audio|lock|primed|ringvol|dnd|recents|callnote|\.dial$/i);
    }
  });

  it("collects only allowlisted keys", () => {
    const s = new Mem();
    s.setItem("dialdeck.theme", "dark");
    s.setItem("dialdeck.intercom.7", '{"mode":"all"}');
    s.setItem("dialdeck.intercom.8", '{"mode":"nobody"}'); // another user's
    s.setItem("dialdeck.dev.mic", "abc");
    s.setItem("dialdeck.audio", "{}");
    s.setItem("dialdeck.applock", "1");
    expect(collect(s, 7)).toEqual({ "dialdeck.theme": "dark", "dialdeck.intercom": '{"mode":"all"}' });
  });

  it("keeps device-only fields out and keeps the local value on apply", () => {
    const s = new Mem();
    s.setItem("dialdeck.ringstyle", JSON.stringify({ ringMode: "ring", ringHere: false }));
    expect(JSON.parse(collect(s, 1)["dialdeck.ringstyle"]!)).toEqual({ ringMode: "ring" });
    applyDoc(s, 1, { "dialdeck.ringstyle": JSON.stringify({ ringMode: "vibrate", ringHere: true }) });
    expect(JSON.parse(s.getItem("dialdeck.ringstyle")!)).toEqual({ ringMode: "vibrate", ringHere: false });
  });

  it("applies a remote document, per user keys under the user id, and ignores unknown keys", () => {
    const s = new Mem();
    s.setItem("dialdeck.haptics", "1");
    const changed = applyDoc(s, 3, {
      "dialdeck.theme": "light",
      "dialdeck.intercom": '{"mode":"listed"}',
      "dialdeck.dev.mic": "evil",
      "dialdeck.audio": "{}",
    });
    expect(s.getItem("dialdeck.theme")).toBe("light");
    expect(s.getItem("dialdeck.intercom.3")).toBe('{"mode":"listed"}');
    expect(s.getItem("dialdeck.dev.mic")).toBeNull();
    expect(s.getItem("dialdeck.audio")).toBeNull();
    expect(s.getItem("dialdeck.haptics")).toBeNull(); // removed on the other device
    expect(changed.sort()).toEqual(["dialdeck.haptics", "dialdeck.intercom", "dialdeck.theme"]);
  });

  it("is extendable with one line", () => {
    const keys: SyncKey[] = [...SYNC_KEYS, { name: "dialdeck.accent" }];
    const s = new Mem();
    s.setItem("dialdeck.accent", "violet");
    expect(collect(s, 1, keys)).toEqual({ "dialdeck.accent": "violet" });
    expect(collect(s, 1)).toEqual({});
  });

  it("recognises synced storage keys", () => {
    expect(isSyncedKey("dialdeck.theme", 1)).toBe(true);
    expect(isSyncedKey("dialdeck.intercom.1", 1)).toBe(true);
    expect(isSyncedKey("dialdeck.intercom.2", 1)).toBe(false);
    expect(isSyncedKey("dialdeck.dev.mic", 1)).toBe(false);
    expect(isSyncedKey("dialdeck.theme", null)).toBe(false);
  });

  it("last write wins", () => {
    expect(decide(0, 500, true)).toBe("pull");
    expect(decide(900, 500, true)).toBe("push");
    expect(decide(500, 500, true)).toBe("none");
    expect(decide(0, 0, true)).toBe("push");
    expect(decide(0, 0, false)).toBe("none");
  });
});
