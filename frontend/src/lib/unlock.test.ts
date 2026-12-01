import { beforeEach, describe, expect, it, vi } from "vitest";

const get = vi.fn();
vi.mock("../api", () => ({ api: { get: (...a: unknown[]) => get(...a) } }));
vi.mock("./webauthn", () => ({ passkeyReauth: vi.fn() }));

import { canPasskeyUnlock, refreshPasskeyUnlock, setPasskeyUnlock } from "./unlock";

describe("refreshPasskeyUnlock", () => {
  beforeEach(() => {
    get.mockReset();
    setPasskeyUnlock(null);
  });
  it("wires the passkey button once a passkey exists, and unwires it when the last one is gone", async () => {
    get.mockResolvedValueOnce({ available: true, items: [{ id: 1 }] });
    await refreshPasskeyUnlock();
    expect(canPasskeyUnlock()).toBe(true);
    get.mockResolvedValueOnce({ available: true, items: [] });
    await refreshPasskeyUnlock();
    expect(canPasskeyUnlock()).toBe(false);
  });
  it("is off when passkeys are unavailable or the request fails", async () => {
    get.mockResolvedValueOnce({ available: false, items: [{ id: 1 }] });
    await refreshPasskeyUnlock();
    expect(canPasskeyUnlock()).toBe(false);
    setPasskeyUnlock(async () => true);
    get.mockRejectedValueOnce(new Error("boom"));
    await refreshPasskeyUnlock();
    expect(canPasskeyUnlock()).toBe(false);
  });
});
