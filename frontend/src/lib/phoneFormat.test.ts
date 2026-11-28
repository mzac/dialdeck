import { describe, expect, it } from "vitest";
import {
  cleanTyped,
  displayPosAfter,
  familyFor,
  formatNumber,
  looksLikeNumber,
  rawCountBefore,
  sanityWarnings,
  toRaw,
} from "./phoneFormat";

describe("familyFor", () => {
  it("prefers the ring region, then the locale", () => {
    expect(familyFor("na", "fr-FR")).toBe("nanp");
    expect(familyFor("uk", "en-US")).toBe("uk");
    expect(familyFor("eu", "de-DE")).toBe("de");
    expect(familyFor("eu", "fr-FR")).toBe("fr");
    expect(familyFor("eu", "es-ES")).toBe("generic");
    expect(familyFor("", "en-AU")).toBe("au");
    expect(familyFor("", "ja-JP")).toBe("jp");
    expect(familyFor("", "en")).toBe("generic");
  });
});

describe("formatNumber", () => {
  it("formats NANP progressively and keeps short extensions raw", () => {
    expect(formatNumber("5551234567", "nanp")).toBe("(555) 123-4567");
    expect(formatNumber("5551234", "nanp")).toBe("555-1234");
    expect(formatNumber("55512345", "nanp")).toBe("(555) 123-45");
    expect(formatNumber("15551234567", "nanp")).toBe("1 (555) 123-4567");
    expect(formatNumber("1001", "nanp")).toBe("1001");
    expect(formatNumber("602", "nanp")).toBe("602");
  });
  it("formats national numbers per region", () => {
    expect(formatNumber("02079460958", "uk")).toBe("020 7946 0958");
    expect(formatNumber("07700900123", "uk")).toBe("07700 900123");
    expect(formatNumber("030123456", "de")).toBe("030 123456");
    expect(formatNumber("01512345678", "de")).toBe("0151 2345678");
    expect(formatNumber("0123456789", "fr")).toBe("01 23 45 67 89");
    expect(formatNumber("0412345678", "au")).toBe("0412 345 678");
    expect(formatNumber("0212345678", "au")).toBe("02 1234 5678");
    expect(formatNumber("0312345678", "jp")).toBe("03-1234-5678");
    expect(formatNumber("09012345678", "jp")).toBe("090-1234-5678");
  });
  it("formats international numbers by calling code", () => {
    expect(formatNumber("+15551234567", "generic")).toBe("+1 (555) 123-4567");
    expect(formatNumber("+442079460958", "nanp")).toBe("+44 20 7946 0958");
    expect(formatNumber("+447700900123", "nanp")).toBe("+44 7700 900123");
    expect(formatNumber("+33123456789", "nanp")).toBe("+33 1 23 45 67 89");
    expect(formatNumber("+61412345678", "nanp")).toBe("+61 412 345 678");
    expect(formatNumber("+81312345678", "nanp")).toBe("+81 3 1234 5678");
    expect(formatNumber("+4930123456", "nanp")).toBe("+49 301 23456");
    expect(formatNumber("+34612345678", "nanp")).toBe("+34 612 345 678");
    expect(formatNumber("+", "nanp")).toBe("+");
    expect(formatNumber("+44", "nanp")).toBe("+44");
  });
  it("leaves codes, addresses and post-dial tones alone", () => {
    expect(formatNumber("*3001#12345#*", "nanp")).toBe("*3001#12345#*");
    expect(formatNumber("alice", "nanp")).toBe("alice");
    expect(formatNumber("bob@example.com", "nanp")).toBe("bob@example.com");
    expect(formatNumber("5551234567,4242#", "nanp")).toBe("(555) 123-4567,4242#");
    expect(formatNumber("", "nanp")).toBe("");
  });
  it("never changes the raw characters", () => {
    for (const raw of ["5551234567", "+442079460958", "0123456789", "+81312345678", "15551234567;12"]) {
      for (const f of ["nanp", "uk", "de", "fr", "au", "jp", "generic"] as const) expect(toRaw(formatNumber(raw, f))).toBe(raw);
    }
  });
});

describe("caret mapping", () => {
  const d = "(555) 123-4567";
  it("counts raw characters before a display position", () => {
    expect(rawCountBefore(d, 0)).toBe(0);
    expect(rawCountBefore(d, 1)).toBe(0);
    expect(rawCountBefore(d, 4)).toBe(3);
    expect(rawCountBefore(d, 7)).toBe(4);
    expect(rawCountBefore(d, d.length)).toBe(10);
  });
  it("finds the display position after the n-th raw character", () => {
    expect(displayPosAfter(d, 0)).toBe(0);
    expect(displayPosAfter(d, 3)).toBe(4);
    expect(displayPosAfter(d, 4)).toBe(7);
    expect(displayPosAfter(d, 10)).toBe(d.length);
    expect(displayPosAfter(d, 99)).toBe(d.length);
  });
});

describe("cleanTyped", () => {
  it("numeric keyboard drops separators only", () => {
    expect(cleanTyped("(555) 123-4567", false)).toBe("5551234567");
  });
  it("text keyboard keeps the number charset and address characters", () => {
    expect(cleanTyped("bob@ex ample.com!", true)).toBe("bob@example.com");
  });
});

describe("looksLikeNumber", () => {
  it("accepts numbers and addresses, rejects prose", () => {
    expect(looksLikeNumber("+1 (555) 123-4567")).toBe(true);
    expect(looksLikeNumber("tel:5551234")).toBe(true);
    expect(looksLikeNumber("bob@example.com")).toBe(true);
    expect(looksLikeNumber("hello there")).toBe(false);
    expect(looksLikeNumber("12")).toBe(false);
    expect(looksLikeNumber("")).toBe(false);
    expect(looksLikeNumber("1".repeat(80))).toBe(false);
  });
});

describe("sanityWarnings", () => {
  const codes = (n: string, f: Parameters<typeof sanityWarnings>[1] = "nanp") => sanityWarnings(n, f).map((w) => w.code);
  it("flags a doubled country code and offers a fix", () => {
    expect(sanityWarnings("+115551234567", "nanp")).toEqual([{ code: "doubledCc", fixed: "+15551234567" }]);
    expect(sanityWarnings("+4444207946095", "uk")[0]).toEqual({ code: "doubledCc", fixed: "+44207946095" });
    expect(codes("+442079460958")).toEqual([]);
    expect(codes("+15551234567")).toEqual([]);
  });
  it("flags 00 followed by +", () => {
    expect(sanityWarnings("00+442079460958", "uk")).toEqual([{ code: "doubleZero", fixed: "+442079460958" }]);
  });
  it("flags numbers too short for their country", () => {
    expect(codes("+155512345")).toEqual(["tooShort"]);
    expect(codes("+44207946")).toEqual(["tooShort"]);
    expect(codes("555123456")).toEqual(["tooShort"]);
    expect(codes("0207946", "uk")).toEqual(["tooShort"]);
  });
  it("leaves extensions, local numbers, codes and addresses alone", () => {
    for (const n of ["", "1001", "602", "911", "5551234", "5551234567", "15551234567", "*67", "alice", "bob@example.com"]) {
      expect(codes(n)).toEqual([]);
    }
    expect(codes("0207946095", "uk")).toEqual([]);
    expect(codes("+155512345,12", "nanp")).toEqual(["tooShort"]); // post-dial tones are not part of the number
    expect(codes("5551234567,4242", "nanp")).toEqual([]);
  });
});
