import { useEffect, useRef, useState } from "react";
import { useT } from "../lib/i18n";
import { lossPct, median, verdictOf, type Level, type NetInput, type Verdict } from "../lib/netVerdict";
import { phone, usePhone } from "../phone/engine";

/** Built-in loopback extension answered and echoed by DialDeck itself (render.ECHO_TEST_EXTEN). */
const ECHO = "*7979";
const ECHO_SECONDS = 10;

const dot: Record<Level, string> = { ok: "bg-ok", warn: "bg-warn", bad: "bg-danger" };
const sleep = (ms: number) => new Promise<void>((r) => window.setTimeout(r, ms));

/** ICE gathering against the account's STUN/TURN servers: which candidate types come back. */
async function gather(): Promise<string[]> {
  const types = new Set<string>();
  const pc = new RTCPeerConnection({ iceServers: phone.iceServers });
  pc.createDataChannel("t");
  await new Promise<void>((done) => {
    const timer = window.setTimeout(done, 6000);
    pc.onicecandidate = (e) => {
      if (!e.candidate) {
        clearTimeout(timer);
        done();
      } else if (e.candidate.type) types.add(e.candidate.type);
    };
    void pc.createOffer().then((o) => pc.setLocalDescription(o));
  });
  pc.close();
  return ["host", "srflx", "relay"].filter((x) => types.has(x));
}

type Echo = NonNullable<NetInput["echo"]>;

/** A 10 s call to *7979: sample RTT, loss and jitter while the server echoes our audio back. Null if it never connected. */
async function echoCall(tick: (left: number) => void, cancelled: () => boolean): Promise<Echo | null> {
  void phone.dial(ECHO);
  const activeCall = () => usePhone.getState().calls.find((c) => c.direction === "out" && c.state === "active");
  const pending = () => usePhone.getState().calls.some((c) => c.direction === "out" && c.state !== "ended");
  // dial() resolves the mic and line before the call shows up in the store, so only a call that appeared and then
  // ended counts as "never connected"; one that never appears is cut off by the 10 s cap.
  let seen = false;
  for (let i = 0; i < 100 && !activeCall(); i++) {
    seen ||= pending();
    if (cancelled() || (seen && !pending())) break;
    await sleep(100);
  }
  const call = activeCall();
  if (!call) {
    phone.hangup();
    return null;
  }
  const rtts: number[] = [];
  const jit: number[] = [];
  let first: { r: number; l: number } | null = null;
  let last = { r: 0, l: 0, bytes: 0 };
  let path = "";
  for (let s = ECHO_SECONDS; s > 0; s--) {
    tick(s);
    await sleep(1000);
    if (cancelled() || !usePhone.getState().calls.some((c) => c.id === call.id && c.state === "active")) break;
    const st = await phone.stats(call.id);
    if (!st) continue;
    first ??= { r: st.packetsReceived, l: st.packetsLost };
    last = { r: st.packetsReceived, l: st.packetsLost, bytes: st.bytesReceived };
    rtts.push(st.rttMs);
    jit.push(st.jitterMs);
    path = `${st.localCandidate} ${st.remoteCandidate}`;
  }
  phone.hangup(call.id);
  const recv = last.r - (first?.r ?? 0);
  return { ran: true, mediaFlowed: last.bytes > 0 && last.r > 0, path, rttMs: median(rtts), lossPct: lossPct(recv, last.l - (first?.l ?? 0)), jitterMs: median(jit) };
}

/** Settings > Diagnostics: the full network test (ICE paths, UDP, TURN verdict, RTT and loss via the echo call). */
export default function NetworkTest() {
  const t = useT();
  const reg = usePhone((s) => s.reg);
  const [step, setStep] = useState("");
  const [running, setRunning] = useState(false);
  const [res, setRes] = useState<{ cands: string[]; verdict: Verdict; skip: string } | null>(null);
  const stopped = useRef(false);

  // Leaving the page stops sampling and hangs up the echo call.
  useEffect(
    () => () => {
      stopped.current = true;
      const echoCall = usePhone.getState().calls.find((c) => c.direction === "out" && c.remote.includes("7979"));
      if (echoCall) phone.hangup(echoCall.id);
    },
    [],
  );

  async function run() {
    stopped.current = false;
    setRunning(true);
    setRes(null);
    setStep(t("diag.net.step.ice"));
    let cands: string[] = [];
    try {
      cands = await gather();
    } catch {
      /* no WebRTC: leave empty */
    }
    let echo: Echo | null = null;
    let skip = "";
    if (usePhone.getState().calls.some((c) => c.state !== "ended")) skip = t("diag.net.skip.busy");
    else if (usePhone.getState().reg !== "registered") skip = t("diag.net.skip.offline");
    else {
      echo = await echoCall((s) => setStep(t("diag.net.step.echo", { s })), () => stopped.current);
      if (!echo) skip = t("diag.net.skip.failed");
    }
    const verdict = verdictOf({ configured: phone.iceServers.length > 0, candidates: cands, echo });
    // A call that never connected means nothing flowed: report it as the audio problem it is.
    if (skip === t("diag.net.skip.failed")) verdict.rows.push({ id: "udp", level: "bad" });
    if (!stopped.current) setRes({ cands, verdict, skip });
    setStep("");
    setRunning(false);
  }

  const rowLabel = (id: string) =>
    id === "stun" ? t("diag.net.row.stun") : id === "turn" ? t("diag.net.row.turn") : id === "udp" ? t("diag.net.row.udp") : id === "rtt" ? t("diag.net.row.rtt") : t("diag.net.row.loss");
  const stateLabel = (l: Level) => (l === "ok" ? t("diag.net.state.ok") : l === "warn" ? t("diag.net.state.warn") : t("diag.net.state.bad"));
  const detail = (id: string, level: Level): string => {
    if (id === "stun") return t(level === "ok" && res?.cands.includes("srflx") ? "diag.net.stun.found" : phone.iceServers.length ? "diag.net.stun.missing" : "diag.net.stun.unset");
    if (id === "turn") return t(res?.cands.includes("relay") ? "diag.net.turn.found" : "diag.net.turn.missing");
    if (id === "udp") return t(level === "ok" ? "diag.net.udp.ok" : level === "warn" ? "diag.net.udp.relay" : "diag.net.udp.bad");
    return "";
  };

  return (
    <section aria-labelledby="nt-title">
      <h2 id="nt-title" className="mb-2 text-sm font-medium text-muted">
        {t("diag.net.title")}
      </h2>
      <div className="card space-y-3 px-4 py-3">
        <p className="text-xs text-muted">{t("diag.net.help")}</p>
        <button className="btn-ghost w-full" disabled={running} onClick={() => void run()}>
          {running ? t("diag.net.running") : t("diag.net.run")}
        </button>
        {running && (
          <button className="btn-ghost w-full" onClick={() => (stopped.current = true)}>
            {t("diag.net.cancel")}
          </button>
        )}
        <p className="min-h-4 text-sm text-muted" role="status">
          {step}
        </p>
        {reg !== "registered" && !running && !res && <p className="text-xs text-muted">{t("diag.net.skip.offline")}</p>}
        {res && (
          <div className="space-y-2 text-sm">
            <p className={res.verdict.level === "ok" ? "text-ok" : res.verdict.level === "warn" ? "text-warn" : "text-danger"} role="status" aria-label={t("diag.net.verdictLabel")}>
              {t(res.verdict.key)}
            </p>
            <p className="text-xs text-muted">{t(res.verdict.turnNeeded ? "diag.net.turnNeeded" : "diag.net.turnNotNeeded")}</p>
            <p className="text-xs text-muted">{t("diag.net.candidates", { types: res.cands.join(", ") || t("diag.net.none") })}</p>
            {res.skip && <p className="text-xs text-warn">{t("diag.net.skipEcho", { why: res.skip })}</p>}
            <ul className="divide-y divide-border">
              {[...new Map(res.verdict.rows.map((r) => [r.id, r])).values()].map((r) => (
                <li key={r.id} className="flex items-center gap-3 py-2" aria-label={`${rowLabel(r.id)}: ${stateLabel(r.level)}`}>
                  <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot[r.level]}`} aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="block">{rowLabel(r.id)}</span>
                    <span className="block text-xs text-muted">{r.value ?? detail(r.id, r.level)}</span>
                  </span>
                  <span className="text-xs text-muted">{stateLabel(r.level)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
