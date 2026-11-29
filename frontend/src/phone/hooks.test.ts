import { describe, expect, it, vi } from "vitest";
import type { Call } from "./engine";
import { allowedHeaders, Emitter, firstVerdict, inviteHeaders, Registry, type IncomingInterceptor, type PhoneEvents } from "./hooks";
import { wantsCredRetry } from "./resilience";

const call = { id: "1" } as Call;
const hdr = inviteHeaders(() => []);

describe("Registry / interceptors", () => {
  it("runs lower priority first, ties in registration order", () => {
    const r = new Registry<IncomingInterceptor>();
    const order: string[] = [];
    r.add(() => void order.push("b"), 5);
    r.add(() => void order.push("a1"), 0);
    r.add(() => void order.push("a2"), 0);
    firstVerdict(r.all(), call, hdr);
    expect(order).toEqual(["a1", "a2", "b"]);
  });
  it("first non-void verdict wins and later ones are not asked", () => {
    const late = vi.fn();
    const r = new Registry<IncomingInterceptor>();
    r.add(() => ({ silent: true }), 1);
    r.add(() => ({ badge: "x" }), 0);
    r.add(late, 2);
    expect(firstVerdict(r.all(), call, hdr)).toEqual({ badge: "x" });
    expect(late).not.toHaveBeenCalled();
  });
  it("skips a throwing interceptor and supports removal", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const r = new Registry<IncomingInterceptor>();
    r.add(() => {
      throw new Error("boom");
    });
    const off = r.add(() => ({ silent: true }));
    expect(firstVerdict(r.all(), call, hdr)).toEqual({ silent: true });
    off();
    expect(firstVerdict(r.all(), call, hdr)).toBeUndefined();
  });
});

describe("Emitter", () => {
  it("delivers events, survives a throwing listener, and unsubscribes", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const e = new Emitter<PhoneEvents>();
    const got: string[] = [];
    e.on("dtmf", () => {
      throw new Error("x");
    });
    const off = e.on("dtmf", (d) => void got.push(d));
    e.emit("dtmf", "5", null);
    off();
    e.emit("dtmf", "6", null);
    expect(got).toEqual(["5"]);
  });
});

describe("allowedHeaders", () => {
  it("keeps only X-DialDeck-* lines", () => {
    expect(allowedHeaders(["X-DialDeck-Intercom: 1", "From: evil", "x-dialdeck-a: b\r\nVia: c", "Alert-Info: x"])).toEqual(["X-DialDeck-Intercom: 1"]);
  });
});

describe("wantsCredRetry", () => {
  it("retries a first auth refusal that came before any provisional response", () => {
    for (const code of [401, 403, 407]) expect(wantsCredRetry(code, false)).toBe(true);
  });
  it("does not retry other codes, a refusal after ringing, or a second time", () => {
    expect(wantsCredRetry(486, false)).toBe(false);
    expect(wantsCredRetry(403, true)).toBe(false);
    expect(wantsCredRetry(403, false, true)).toBe(false);
  });
});
