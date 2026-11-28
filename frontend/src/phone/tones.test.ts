import { afterEach, describe, expect, it, vi } from "vitest";
import { guessRegion, REGIONS, type Region, ringtoneUrl } from "./tones";

afterEach(() => vi.unstubAllGlobals());

function guess(lang: string, tz: string): Region {
  vi.stubGlobal("navigator", { language: lang });
  vi.stubGlobal("Intl", { DateTimeFormat: () => ({ resolvedOptions: () => ({ timeZone: tz }) }) });
  return guessRegion();
}

describe("ringback regions", () => {
  it("every cadence alternates on/off with positive durations", () => {
    for (const [r, v] of Object.entries(REGIONS)) {
      expect(v.cadence.length % 2, r).toBe(0);
      expect(v.cadence.every((d) => d > 0), r).toBe(true);
      expect(v.freqs.length, r).toBeGreaterThan(0);
    }
  });
  it("cycle lengths", () => {
    const total = (r: Region) => REGIONS[r].cadence.reduce((a, b) => a + b, 0);
    expect(total("na")).toBe(6);
    expect(total("eu")).toBe(5);
    expect(total("uk")).toBeCloseTo(3);
    expect(total("jp")).toBe(3);
  });
  it("guesses the region from language and time zone", () => {
    expect(guess("en-GB", "Europe/London")).toBe("uk");
    expect(guess("en-US", "Europe/Dublin")).toBe("uk");
    expect(guess("en-AU", "Australia/Sydney")).toBe("au");
    expect(guess("ja-JP", "Asia/Tokyo")).toBe("jp");
    expect(guess("de-DE", "Europe/Berlin")).toBe("eu");
    expect(guess("en-US", "America/New_York")).toBe("na");
  });
});

describe("ringtoneUrl", () => {
  it("resolves built-in and custom ids, rejects others", () => {
    expect(ringtoneUrl("builtin:classic")).toBe("/ringtones/classic.mp3");
    expect(ringtoneUrl("custom:42")).toBe("/api/ringtones/42/file");
    expect(ringtoneUrl("other:1")).toBeUndefined();
    expect(ringtoneUrl("builtin:../x")).toBeUndefined();
  });
});
