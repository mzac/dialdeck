import { describe, expect, it } from "vitest";
import { allowedPages, effectiveMode, type ServerMode } from "./modes";
import { SYNC_KEYS } from "./settingsSync";

const srv = (mode: ServerMode["mode"]): ServerMode => ({ mode, locked: mode !== "normal", expires_at: null, applock_set: false });

describe("effectiveMode", () => {
  it("is normal until the server says otherwise", () => {
    expect(effectiveMode(null, false)).toBe("normal");
    expect(effectiveMode(srv("normal"), false)).toBe("normal");
    expect(effectiveMode(srv("simple"), false)).toBe("simple");
  });
  it("kiosk and guest beat simple; the device kiosk flag makes any account a kiosk", () => {
    expect(effectiveMode(srv("guest"), true)).toBe("guest");
    expect(effectiveMode(srv("kiosk"), false)).toBe("kiosk");
    expect(effectiveMode(srv("simple"), true)).toBe("kiosk");
    expect(effectiveMode(null, true)).toBe("kiosk");
  });
});

describe("allowedPages", () => {
  it("kiosk and guest only reach the phone page", () => {
    expect(allowedPages("kiosk", true)).toEqual(["phone"]);
    expect(allowedPages("guest", false)).toEqual(["phone"]);
  });
  it("simple hides Accounts and Settings until the PIN gate was passed", () => {
    expect(allowedPages("simple", false)).toEqual(["phone", "recents", "contacts"]);
    expect(allowedPages("simple", true)).toBeNull();
    expect(allowedPages("normal", false)).toBeNull();
  });
});

describe("sync policy", () => {
  it("never syncs the app lock or the kiosk device flag", () => {
    for (const k of SYNC_KEYS) {
      expect(k.name.startsWith("dialdeck.applock")).toBe(false);
      expect(k.name.startsWith("dialdeck.kiosk")).toBe(false);
      expect(k.name.startsWith("dialdeck.lock")).toBe(false);
    }
  });
});
