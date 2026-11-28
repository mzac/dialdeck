import { describe, expect, it } from "vitest";
import { contactHasNumber, displayName, matchContact, matchFavorite } from "./contacts";
import type { Contact } from "./contactsStore";

const contact = (id: number, name: string, ...nums: string[]) =>
  ({ id, name, company: "", notes: "", numbers: nums.map((number) => ({ label: "mobile", number })) }) as unknown as Contact;

const list = [contact(1, "Alice Demo", "+1 (555) 123-4567"), contact(2, "Echo Tester", "*7979"), contact(3, "Bob", "1002", "555 1002")];

describe("matchContact", () => {
  it("matches exactly, ignoring formatting", () => {
    expect(matchContact("1002", list)?.contact.name).toBe("Bob");
    expect(matchContact("*7979", list)?.contact.name).toBe("Echo Tester");
  });
  it("matches +country / trunk variants by their last 7 digits", () => {
    expect(matchContact("5551234567", list)?.contact.name).toBe("Alice Demo");
    expect(matchContact("+15551002", list)?.contact.name).toBe("Bob");
  });
  it("never suffix-matches short numbers or feature codes", () => {
    expect(matchContact("4567", list)).toBeUndefined();
    expect(matchContact("#7979", list)).toBeUndefined();
    expect(matchContact("", list)).toBeUndefined();
  });
  it("returns which number matched", () => {
    expect(matchContact("+15551002", list)?.number.number).toBe("555 1002");
  });
});

describe("contactHasNumber / displayName", () => {
  it("applies the same rule", () => {
    expect(contactHasNumber(list[0], "15551234567")).toBe(true);
    expect(contactHasNumber(list[0], "1002")).toBe(false);
  });
  it("falls back to the given name, or empty", () => {
    expect(displayName("9999999", "Carol")).toBe("Carol");
    expect(displayName("9999999", "9999999")).toBe("9999999");
    expect(displayName("9999999")).toBe("");
  });
  it("favorites match too", () => {
    const fav = [{ id: 1, name: "Pizza", number: "+1 555 000 1111" }] as unknown as Parameters<typeof matchFavorite>[1];
    expect(matchFavorite("5550001111", fav)?.name).toBe("Pizza");
    expect(matchFavorite("1234", fav)).toBeUndefined();
  });
});
