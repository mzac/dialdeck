import { describe, expect, it } from "vitest";
import { nextTip } from "./Tips";
import { notesFor } from "./WhatsNew";

describe("nextTip", () => {
  it("starts at the first tip", () => expect(nextTip(null, 100)).toBe(0));
  it("shows at most one per day", () => expect(nextTip("100:2", 100)).toBeNull());
  it("rotates on the next day and wraps", () => {
    expect(nextTip("100:2", 101)).toBe(3);
    expect(nextTip("100:5", 101)).toBe(0);
  });
});

describe("notesFor", () => {
  it("finds a release with or without the v", () => {
    expect(notesFor("1.1.0")?.items.length).toBeGreaterThan(0);
    expect(notesFor("v1.1.0")).not.toBeNull();
  });
  it("has nothing for dev builds", () => expect(notesFor("dev")).toBeNull());
});
