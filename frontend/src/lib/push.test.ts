import { describe, expect, it } from "vitest";
import { isDialDeckWorker } from "./push";

const reg = (scope: string, scriptURL?: string) => ({ scope, active: scriptURL ? { scriptURL } : null });

describe("isDialDeckWorker", () => {
  it("accepts the marked worker and the old unmarked one at its own scope", () => {
    expect(isDialDeckWorker(reg("https://h/", "https://h/sw.js?app=dialdeck"))).toBe(true);
    expect(isDialDeckWorker(reg("https://h/", "https://h/sw.js"))).toBe(true);
  });
  it("rejects other apps' workers", () => {
    expect(isDialDeckWorker(reg("https://h/", "https://h/other/sw.js"))).toBe(false);
    expect(isDialDeckWorker(reg("https://h/", "https://h/sw.js?app=blog"))).toBe(false);
    expect(isDialDeckWorker(reg("https://h/", "https://h/service-worker.js"))).toBe(false);
    expect(isDialDeckWorker(reg("https://h/"))).toBe(false);
  });
});
