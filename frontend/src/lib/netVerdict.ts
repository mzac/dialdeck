/** Pure helpers for the Diagnostics network test (NetworkTest.tsx): turn raw measurements into a plain-language verdict. */

export type NetInput = {
  configured: boolean; // the server handed out STUN/TURN servers
  candidates: string[]; // candidate types seen while gathering: host, srflx, relay
  echo: null | { ran: true; mediaFlowed: boolean; path: string; rttMs: number | null; lossPct: number | null; jitterMs: number | null };
};
export type Level = "ok" | "warn" | "bad";
export type Row = { id: "stun" | "turn" | "udp" | "rtt" | "loss"; level: Level; value?: string };
export type VerdictKey = "diag.net.v.good" | "diag.net.v.turn" | "diag.net.v.blocked" | "diag.net.v.quality" | "diag.net.v.local" | "diag.net.v.noecho";
export type Verdict = { key: VerdictKey; level: Level; turnNeeded: boolean; rows: Row[] };

/** Median of the positive numbers, or null. */
export function median(xs: number[]): number | null {
  const a = xs.filter((x) => x > 0).sort((p, q) => p - q);
  return a.length ? a[Math.floor(a.length / 2)] : null;
}

/** Loss in percent between two cumulative (received, lost) readings. */
export function lossPct(recv: number, lost: number): number | null {
  const total = recv + lost;
  return total > 0 ? Math.max(0, (lost / total) * 100) : null;
}

export function verdictOf(i: NetInput): Verdict {
  const has = (t: string) => i.candidates.includes(t);
  const rows: Row[] = [];
  rows.push({ id: "stun", level: has("srflx") ? "ok" : i.configured ? "warn" : "ok" });
  rows.push({ id: "turn", level: has("relay") ? "ok" : "ok" });
  const e = i.echo;
  const direct = !!e && e.mediaFlowed && !/relay/.test(e.path);
  const viaTurn = !!e && e.mediaFlowed && /relay/.test(e.path);
  if (e) {
    rows.push({ id: "udp", level: direct ? "ok" : viaTurn ? "warn" : "bad" });
    if (e.rttMs !== null) rows.push({ id: "rtt", level: e.rttMs < 150 ? "ok" : e.rttMs < 300 ? "warn" : "bad", value: `${e.rttMs} ms` });
    if (e.lossPct !== null) rows.push({ id: "loss", level: e.lossPct < 1 ? "ok" : e.lossPct < 5 ? "warn" : "bad", value: `${e.lossPct.toFixed(1)}%` });
  }
  if (!e) {
    const noUdp = i.configured && !has("srflx") && !has("relay");
    return { key: noUdp ? "diag.net.v.blocked" : "diag.net.v.noecho", level: noUdp ? "bad" : "warn", turnNeeded: noUdp, rows };
  }
  if (!e.mediaFlowed) return { key: "diag.net.v.blocked", level: "bad", turnNeeded: !has("relay"), rows };
  if (viaTurn) return { key: "diag.net.v.turn", level: "warn", turnNeeded: true, rows };
  const poor = rows.some((r) => (r.id === "rtt" || r.id === "loss") && r.level !== "ok");
  if (poor) return { key: "diag.net.v.quality", level: rows.some((r) => r.level === "bad") ? "bad" : "warn", turnNeeded: false, rows };
  return { key: !i.configured && !has("srflx") ? "diag.net.v.local" : "diag.net.v.good", level: "ok", turnNeeded: false, rows };
}
