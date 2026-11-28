import { describe, expect, it } from "vitest";
import { applyDialRules, NO_RULES } from "./dialRules";

const rules = (o: Partial<typeof NO_RULES>) => ({ ...NO_RULES, ...o });

describe("applyDialRules", () => {
  it("only cleans when there are no rules", () => {
    expect(applyDialRules("+1 (555) 123-4567", NO_RULES)).toBe("+15551234567");
    expect(applyDialRules("*72 #", NO_RULES)).toBe("*72#");
  });
  it("strips the home country code", () => {
    const r = rules({ strip_country_code: "44" });
    expect(applyDialRules("+44 20 7946 0958", r)).toBe("2079460958");
    expect(applyDialRules("+1 555 123 4567", r)).toBe("+15551234567");
  });
  it("replaces a leading plus", () => {
    expect(applyDialRules("+33142685300", rules({ plus_replacement: "00" }))).toBe("0033142685300");
  });
  it("strip wins over replacement for the home code", () => {
    const r = rules({ strip_country_code: "1", plus_replacement: "011" });
    expect(applyDialRules("+15551234567", r)).toBe("5551234567");
    expect(applyDialRules("+442079460958", r)).toBe("011442079460958");
  });
  it("adds the outside-line prefix only to long all-digit numbers", () => {
    const r = rules({ outside_line_prefix: "9", min_length_for_prefix: 7 });
    expect(applyDialRules("5551234", r)).toBe("95551234");
    expect(applyDialRules("1001", r)).toBe("1001");
    expect(applyDialRules("*7979123", r)).toBe("*7979123");
    expect(applyDialRules("+15551234567", r)).toBe("+15551234567");
  });
});
