import { describe, expect, it } from "vitest";
import { lossPct, median, verdictOf } from "./netVerdict";

const echo = (o: Partial<NonNullable<Parameters<typeof verdictOf>[0]["echo"]>> = {}) => ({ ran: true as const, mediaFlowed: true, path: "host", rttMs: 20, lossPct: 0, jitterMs: 2, ...o });

describe("network verdict", () => {
  it("median and loss", () => {
    expect(median([0, 30, 10, 20])).toBe(20);
    expect(median([0])).toBeNull();
    expect(lossPct(98, 2)).toBeCloseTo(2);
    expect(lossPct(0, 0)).toBeNull();
  });

  it("good direct path", () => {
    const v = verdictOf({ configured: true, candidates: ["host", "srflx"], echo: echo() });
    expect(v.key).toBe("diag.net.v.good");
    expect(v.rows.find((r) => r.id === "udp")?.level).toBe("ok");
    expect(v.turnNeeded).toBe(false);
  });

  it("local only with no STUN configured is fine", () => {
    expect(verdictOf({ configured: false, candidates: ["host"], echo: echo() }).key).toBe("diag.net.v.local");
  });

  it("relay path means TURN is needed", () => {
    const v = verdictOf({ configured: true, candidates: ["host", "relay"], echo: echo({ path: "relay" }) });
    expect(v.key).toBe("diag.net.v.turn");
    expect(v.turnNeeded).toBe(true);
  });

  it("no media in the echo call: UDP blocked", () => {
    const v = verdictOf({ configured: true, candidates: ["host"], echo: echo({ mediaFlowed: false }) });
    expect(v.key).toBe("diag.net.v.blocked");
    expect(v.turnNeeded).toBe(true);
    expect(v.rows.find((r) => r.id === "udp")?.level).toBe("bad");
  });

  it("high loss is a quality warning", () => {
    const v = verdictOf({ configured: true, candidates: ["host", "srflx"], echo: echo({ lossPct: 7 }) });
    expect(v.key).toBe("diag.net.v.quality");
    expect(v.level).toBe("bad");
  });

  it("without the echo call, falls back to candidates", () => {
    expect(verdictOf({ configured: true, candidates: ["host"], echo: null }).key).toBe("diag.net.v.blocked");
    expect(verdictOf({ configured: false, candidates: ["host"], echo: null }).key).toBe("diag.net.v.noecho");
  });
});
