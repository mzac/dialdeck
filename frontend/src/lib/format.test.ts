import { describe, expect, it } from "vitest";
import { firstDayOfWeek, formatDuration, formatRelative, formatTime, relativeDay, weekdays } from "./format";
import { setFormatPrefs } from "./i18n";

describe("format", () => {
  it("formats durations", () => {
    expect(formatDuration(0, "en")).toBe("0:00");
    expect(formatDuration(83, "en")).toBe("1:23");
    expect(formatDuration(3725, "en")).toBe("1:02:05");
  });
  it("honours the 12/24-hour preference", () => {
    const d = new Date(2024, 0, 5, 15, 7);
    setFormatPrefs({ hourCycle: "h23" });
    expect(formatTime(d, "en-US")).toBe("15:07");
    setFormatPrefs({ hourCycle: "h12" });
    expect(formatTime(d, "en-US")).toMatch(/^3:07\sPM$/);
    setFormatPrefs({ hourCycle: "" });
  });
  it("names today and yesterday, then weekdays", () => {
    const now = new Date(2024, 0, 10, 12);
    expect(relativeDay(new Date(2024, 0, 10, 1), now, "en")).toBe("Today");
    expect(relativeDay(new Date(2024, 0, 9, 23), now, "en")).toBe("Yesterday");
    expect(relativeDay(new Date(2024, 0, 6), now, "en")).toBe("Saturday");
    expect(relativeDay(new Date(2023, 5, 1), now, "en")).toContain("2023");
  });
  it("formats relative times", () => {
    const now = new Date(2024, 0, 10, 12);
    expect(formatRelative(new Date(2024, 0, 10, 11, 55), now, "en")).toBe("5 minutes ago");
    expect(formatRelative(new Date(2024, 0, 10, 15), now, "en")).toBe("in 3 hours");
  });
  it("lets the user choose the first day of the week", () => {
    setFormatPrefs({ weekStart: 1 });
    expect(firstDayOfWeek("en-US")).toBe(1);
    expect(weekdays("short", "en-US")[0]).toEqual({ day: 1, label: "Mon" });
    setFormatPrefs({ weekStart: -1 });
    expect(firstDayOfWeek("de")).toBe(1);
  });
});
