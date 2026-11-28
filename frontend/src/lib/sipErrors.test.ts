import { afterEach, describe, expect, it } from "vitest";
import { humanSipError, humanTransportError, setPolicyRestricted, sipErrorLine } from "./sipErrors";

afterEach(() => setPolicyRestricted(false));

describe("humanSipError", () => {
  it("knows the common codes", () => {
    expect(humanSipError(486).title).toBe("Busy");
    expect(humanSipError(404).title).toBe("Number not found");
    expect(humanSipError(603).fix).toBeUndefined();
  });
  it("treats 407 like 401", () => {
    expect(humanSipError(407)).toEqual(humanSipError(401));
  });
  it("falls back by class and includes the reason", () => {
    expect(humanSipError(504, "Gateway Time-out").detail).toContain("504 Gateway Time-out");
    expect(humanSipError(699).title).toBe("Call refused");
    expect(humanSipError(418).title).toBe("Call failed");
  });
  it("blames the policy for a 403 before ringing on restricted accounts", () => {
    expect(humanSipError(403).title).toBe("Not allowed");
    setPolicyRestricted(true);
    expect(humanSipError(403).title).toBe("Not allowed on this account");
    expect(humanSipError(403, "", true).title).toBe("Not allowed");
  });
  it("formats one-liners", () => {
    expect(sipErrorLine(humanSipError(486))).toBe("Busy. Try again in a moment.");
    expect(sipErrorLine(humanSipError(487))).toBe("Cancelled");
    expect(humanTransportError("ice")).toEqual(humanTransportError("media"));
  });
});
