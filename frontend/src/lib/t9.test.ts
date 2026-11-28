import { describe, expect, it } from "vitest";
import type { Contact } from "./contactsStore";
import { indexContacts, nameKeys, nameScore, numberScore, t9 } from "./t9";

describe("t9", () => {
  it("maps letters to keypad digits", () => {
    expect(t9("Echo")).toBe("3246");
    expect(t9("Jane")).toBe("5263");
    expect(t9("pqrs wxyz")).toBe("77779999");
  });
  it("folds accents and drops punctuation", () => {
    expect(t9("Zoë-Élise")).toBe("96335473");
    expect(t9("a b.c")).toBe("222");
    expect(t9("Room 12")).toBe("766612");
  });
});

describe("scoring", () => {
  const jane = nameKeys("Jane Bloggs");
  it("ranks first-word prefix, other word, initials, contains", () => {
    expect(nameScore(jane, "526")).toBe(0);
    expect(nameScore(jane, "25")).toBe(1);
    expect(nameScore(nameKeys("Bob Alice"), "25")).toBe(1);
    expect(nameScore(nameKeys("Bob Alice"), "22")).toBe(2);
    expect(nameScore(jane, "52")).toBe(0);
    expect(nameScore(nameKeys("Mr Echo"), "246")).toBe(3);
    expect(nameScore(nameKeys("Mr Echo"), "999")).toBe(-1);
    expect(nameScore(jane, "")).toBe(-1);
    expect(nameScore(jane, "999")).toBe(-1);
  });
  it("matches numbers by prefix or substring from three digits", () => {
    expect(numberScore("1001", "100")).toBe(4);
    expect(numberScore("21001", "100")).toBe(5);
    expect(numberScore("1001", "10")).toBe(-1);
    expect(numberScore("", "100")).toBe(-1);
  });
});

describe("indexContacts", () => {
  const c = [{ id: 1, name: "Alice Demo", company: "", notes: "", numbers: [{ label: "mobile", number: "+1 (555) 100-2000" }] }] as unknown as Contact[];
  it("indexes once per array", () => {
    const a = indexContacts(c);
    expect(indexContacts(c)).toBe(a);
    expect(a[0].nums[0].digits).toBe("15551002000");
    expect(a[0].keys.initials).toBe("23");
  });
});
