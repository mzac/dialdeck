import { describe, expect, it } from "vitest";
import { recentErrors, scrub } from "./errors";

describe("recentErrors", () => {
  it("keeps only error-like lines and strips numbers and secrets", () => {
    const out = recentErrors([
      { t: 0, msg: "registered" },
      { t: 1000, msg: "INVITE to 0049 30 1234567 failed: 486" },
      { t: 2000, msg: "auth failed: password=hunter2" },
    ]);
    expect(out).toHaveLength(2);
    expect(out[0]).toContain("[number]");
    expect(out[0]).not.toContain("1234567");
    expect(out[1]).toContain("[removed]");
    expect(out.join("")).not.toContain("hunter2");
  });
  it("scrubs short extensions and registration errors too", () => {
    expect(recentErrors([{ t: 0, msg: "call to 2001 failed, also 112" }])[0]).not.toMatch(/2001|112/);
    expect(scrub("rejected for user 4711")).toBe("rejected for user [number]");
    expect(scrub("auth token abc")).toBe("[removed]");
  });
  it("caps the list at the most recent lines", () => {
    const log = Array.from({ length: 40 }, (_, i) => ({ t: i, msg: `error ${i}` }));
    expect(recentErrors(log, 5)).toHaveLength(5);
  });
});
