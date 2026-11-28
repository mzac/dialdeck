// #120: a MOS-like call quality score from media stats samples (simplified ITU-T G.107 E-model). Pure, no React.

export type StatSample = { packetsReceived: number; packetsLost: number; jitterMs: number; rttMs: number };
export type QualitySummary = { mos: number; rtt_ms: number; jitter_ms: number; loss_pct: number };

/** MOS (1 to 4.5) from round-trip time, jitter and packet loss. */
export function mosFromMetrics(rttMs: number, jitterMs: number, lossPct: number): number {
  const rtt = Math.max(0, rttMs || 0);
  const jitter = Math.max(0, jitterMs || 0);
  const loss = Math.min(100, Math.max(0, lossPct || 0));
  // one-way delay including a jitter-buffer allowance and ~10 ms codec delay
  const d = rtt / 2 + jitter * 2 + 10;
  let r = d < 160 ? 93.2 - d / 40 : 93.2 - (d - 120) / 10;
  r -= loss * 2.5; // loss impairment
  r = Math.min(100, Math.max(0, r));
  const mos = 1 + 0.035 * r + 7e-6 * r * (r - 60) * (100 - r);
  return Math.round(Math.min(4.5, Math.max(1, mos)) * 100) / 100;
}

export type MosBand = "good" | "fair" | "poor";
export const mosBand = (mos: number): MosBand => (mos >= 4 ? "good" : mos >= 3.3 ? "fair" : "poor");

/**
 * Collects samples (the engine's stats counters are cumulative; jitter and RTT are instantaneous) and summarises the
 * whole call: mean RTT and jitter, loss over the call from the last cumulative counters.
 */
export class QualityTracker {
  private n = 0;
  private rttSum = 0;
  private jitterSum = 0;
  private last: StatSample | null = null;
  push(s: StatSample) {
    if (!s) return;
    this.n++;
    this.rttSum += s.rttMs || 0;
    this.jitterSum += s.jitterMs || 0;
    this.last = s;
  }
  get samples() {
    return this.n;
  }
  /** null when nothing was measured (no packets arrived). */
  summary(): QualitySummary | null {
    const l = this.last;
    if (!l || this.n === 0) return null;
    const total = l.packetsReceived + l.packetsLost;
    if (total <= 0) return null;
    const loss = Math.max(0, (l.packetsLost / total) * 100);
    const rtt = this.rttSum / this.n;
    const jitter = this.jitterSum / this.n;
    return { mos: mosFromMetrics(rtt, jitter, loss), rtt_ms: Math.round(rtt), jitter_ms: Math.round(jitter), loss_pct: Math.round(loss * 10) / 10 };
  }
}
