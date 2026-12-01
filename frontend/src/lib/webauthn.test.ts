import { describe, expect, it } from "vitest";
import { b64uToBuf, bufToB64u, isCancelled } from "./webauthn";

describe("webauthn helpers", () => {
  it("round-trips base64url without padding", () => {
    const bytes = new Uint8Array([0, 250, 251, 252, 253, 254, 255, 1]);
    const s = bufToB64u(bytes.buffer);
    expect(s).not.toMatch(/[+/=]/);
    expect([...new Uint8Array(b64uToBuf(s))]).toEqual([...bytes]);
  });
  it("treats a dismissed prompt as a cancel, not an error", () => {
    expect(isCancelled(new DOMException("x", "NotAllowedError"))).toBe(true);
    expect(isCancelled(new Error("x"))).toBe(false);
  });
});
