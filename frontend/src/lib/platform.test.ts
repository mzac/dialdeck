import { describe, expect, it } from "vitest";
import { IOS_FACTS, IOS_TIPS } from "./platform";

describe("translated string lists (Proxy arrays)", () => {
  it("behave like arrays for map, filter, forEach, spread, length and index", () => {
    expect(IOS_FACTS.length).toBe(5);
    expect(IOS_TIPS.length).toBe(6);
    expect(IOS_FACTS.map((f) => f).length).toBe(5);
    expect(IOS_TIPS.filter((f) => f.length > 0).length).toBe(6);
    let n = 0;
    IOS_FACTS.forEach(() => n++);
    expect(n).toBe(5);
    expect([...IOS_TIPS]).toHaveLength(6);
    expect(IOS_FACTS[0]).toContain("CallKit");
    expect(0 in IOS_FACTS).toBe(true);
    expect(5 in IOS_FACTS).toBe(false);
    expect(Array.isArray(IOS_FACTS)).toBe(true);
    expect(Object.keys(IOS_TIPS)).toEqual(["0", "1", "2", "3", "4", "5"]);
    expect(IOS_TIPS.join("|").split("|")).toHaveLength(6);
  });
});
