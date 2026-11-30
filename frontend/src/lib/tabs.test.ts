import { describe, expect, it } from "vitest";
import { DEFAULT_TABS, normalizeTabs, visibleTabs } from "./tabs";

describe("normalizeTabs", () => {
  it("returns defaults for junk", () => {
    expect(normalizeTabs(null)).toEqual(DEFAULT_TABS);
    expect(normalizeTabs("x")).toEqual(DEFAULT_TABS);
  });
  it("never hides phone or settings and drops unknown tabs", () => {
    const n = normalizeTabs({ hidden: ["phone", "settings", "bogus", "contacts"], order: ["settings", "bogus", "phone"] });
    expect(n.hidden).toEqual(["contacts"]);
    expect(n.order).toEqual(["settings", "phone", "recents", "contacts", "profiles"]);
  });
  it("falls back to phone when the first tab is hidden or unknown", () => {
    expect(normalizeTabs({ first: "recents", hidden: ["recents"] }).first).toBe("phone");
    expect(normalizeTabs({ first: "nope" }).first).toBe("phone");
    expect(normalizeTabs({ first: "contacts" }).first).toBe("contacts");
  });
});

describe("visibleTabs", () => {
  const p = normalizeTabs({ hidden: ["recents", "profiles"] });
  it("filters hidden tabs", () => {
    expect(visibleTabs(p, true)).toEqual(["phone", "contacts", "settings"]);
  });
  it("keeps Accounts while there are no accounts", () => {
    expect(visibleTabs(p, false)).toEqual(["phone", "contacts", "profiles", "settings"]);
  });
});
