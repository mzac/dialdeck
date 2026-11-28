import { ChevronLeft, Mic } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import RingCheck, { takeRingCheckRequest } from "../components/RingCheck";
import { IOS_FACTS, IOS_TIPS, installSteps, isIOS } from "../lib/platform";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { apiUrl } from "../lib/base";
import { useT } from "../lib/i18n";

/** Built-in loopback extension (render.ECHO_TEST_EXTEN): answered and echoed by DialDeck itself, never sent to the PBX. */
const ECHO_TEST_EXTEN = "*7979";

type Stats = Awaited<ReturnType<typeof phone.stats>>;

/** Opened by dialling *3001#12345#*. Everything you'd want when a call has no audio. */
export default function Diagnostics() {
  const t = useT();
  const { user, setPage, status, activeProfileId, profiles, loadStatus } = useApp();
  const { reg, regError, call, log } = usePhone();
  const [stats, setStats] = useState<Stats>(null);
  const [version, setVersion] = useState("");
  const [ringFor, setRingFor] = useState<string | null>(takeRingCheckRequest);
  const profile = profiles.find((p) => p.id === activeProfileId);
  const upstream = status?.profiles.find((p) => p.id === activeProfileId);

  useEffect(() => {
    void loadStatus();
    api.get<{ version: string }>("/api/version").then((v) => setVersion(v.version)).catch(() => {});
    const t = window.setInterval(async () => {
      setStats(await phone.stats());
      void loadStatus();
    }, 1000);
    return () => clearInterval(t);
  }, [loadStatus]);

  const rows: [string, string][] = [
    ["Phone server (Asterisk)", status?.asterisk ?? "…"],
    ["Browser → DialDeck", `${reg}${regError ? ` · ${regError}` : ""}`],
    ["WebSocket", `${phone.uaConnected ? "open" : "closed"} · ${phone.wsUrl || "-"}`],
    ["DialDeck → PBX", upstream ? `${upstream.upstream} · ${upstream.browsers} device(s) on this account` : "-"],
    [
      "Account",
      profile
        ? `${profile.username}@${profile.server_host}${profile.server_port_explicit === false ? "" : `:${profile.server_port}`}/${profile.transport}`
        : "none",
    ],
    ...(upstream?.srv ? [["DNS SRV", t("diag.srv", { target: upstream.srv.target, port: upstream.srv.port })] as [string, string]] : []),
    ["PBX codecs", profile?.codecs.join(", ") ?? "-"],
    ["ICE servers", phone.iceServers.map((s) => String(s.urls)).join(", ") || "none (direct)"],
    ["Secure context", window.isSecureContext ? "yes" : "NO: microphone will be blocked (use HTTPS)"],
    ["Version", version || "…"],
    ["Browser", navigator.userAgent],
  ];

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 pb-10">
      <div className="flex items-center gap-2">
        <button onClick={() => setPage("phone")} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="text-xl font-semibold">Diagnostics</h1>
      </div>

      {user?.role === "admin" && (
        <button className="btn-ghost w-full" onClick={() => setPage("logs")}>
          Logs (admin)
        </button>
      )}

      {ringFor === null ? (
        <button className="btn-ghost w-full" onClick={() => setRingFor("")}>
          Why didn't it ring?
        </button>
      ) : (
        <RingCheck remote={ringFor} />
      )}

      {isIOS() && <IosGuide />}

      <Section title="Connection">
        {rows.map(([k, v]) => (
          <Row key={k} k={k} v={v} />
        ))}
      </Section>

      <Section title={call ? `Live call · ${call.remote} · ${call.state}` : "Live call"}>
        {stats ? (
          <>
            <Row k="Codec (browser leg)" v={stats.codec || "-"} />
            <Row k="Sent / received" v={`${kb(stats.bytesSent)} / ${kb(stats.bytesReceived)}`} />
            <Row
              k="Packets received / lost"
              v={`${stats.packetsReceived} / ${stats.packetsLost}${stats.packetsReceived ? ` (${((stats.packetsLost / (stats.packetsReceived + stats.packetsLost)) * 100).toFixed(1)}%)` : ""}`}
            />
            <Row k="Jitter / round trip" v={`${stats.jitterMs} ms / ${stats.rttMs} ms`} />
            <Row k="Media path (local → remote)" v={`${stats.localCandidate || "?"} → ${stats.remoteCandidate || "?"}`} />
            {stats.bytesReceived === 0 && <p className="px-4 py-2 text-sm text-warn">No audio received yet. See EXTERNAL_IP / UDP ports in the docs.</p>}
          </>
        ) : (
          <p className="px-4 py-3 text-sm text-muted">No call in progress. Start a call and come back here (you can switch pages during a call).</p>
        )}
      </Section>

      <MicTest />

      <NetworkTest />

      <Section title="Audio test (echo)">
        <div className="space-y-3 px-4 py-3">
          <button
            className="btn-ghost w-full"
            disabled={!!call || reg !== "registered"}
            onClick={() => {
              setPage("phone");
              void phone.dial(ECHO_TEST_EXTEN);
            }}
          >
            Test audio (echo)
          </button>
          <p className="text-xs text-muted">
            You should hear yourself. If not, the problem is between this browser and DialDeck (EXTERNAL_IP / UDP ports / TURN). If yes but PBX
            calls have no audio, check the PBX side.
          </p>
          <p className="text-xs text-muted">
            PBX echo test: many PBXs offer one on <code>*43</code> (DialDeck does not intercept it), so you can dial it normally to test the full
            path browser → DialDeck → PBX. DialDeck's own test is <code>{ECHO_TEST_EXTEN}</code>.
          </p>
        </div>
      </Section>

      <Section title="Recent phone events">
        <div className="max-h-64 overflow-y-auto px-4 py-2 font-mono text-xs">
          {log.length === 0 && <p className="text-muted">Nothing yet.</p>}
          {[...log].reverse().map((e, i) => (
            <div key={i} className="py-0.5">
              <span className="text-muted">{new Date(e.t).toLocaleTimeString()}</span> {e.msg}
            </div>
          ))}
        </div>
      </Section>

      <div className="flex gap-3">
        <button className="btn-ghost flex-1" onClick={() => activeProfileId && void phone.connect(activeProfileId, true)}>
          Re-register
        </button>
        <button
          className="btn-ghost flex-1"
          onClick={() => {
            const text = [...rows.map(([k, v]) => `${k}: ${v}`), "", ...log.map((e) => `${new Date(e.t).toISOString()} ${e.msg}`)].join("\n");
            void navigator.clipboard?.writeText(text);
          }}
        >
          Copy report
        </button>
      </div>
    </div>
  );
}

function kb(n: number) {
  return n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${(n / 1024).toFixed(0)} KB`;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-sm font-medium text-muted">{title}</h2>
      <div className="card divide-y divide-border">{children}</div>
    </section>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex flex-col gap-0.5 px-4 py-2.5 sm:flex-row sm:gap-4">
      <span className="shrink-0 text-sm text-muted sm:w-48">{k}</span>
      <span className="min-w-0 text-sm break-words">{v}</span>
    </div>
  );
}

/** Live microphone level, to rule out "the other side can't hear me" on this device. */
function MicTest() {
  const [level, setLevel] = useState<number | null>(null);
  const [error, setError] = useState("");
  const stop = useRef<() => void>(() => {});

  useEffect(() => () => stop.current(), []);

  async function start() {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      const ctx = new AudioContext();
      const analyser = ctx.createAnalyser();
      ctx.createMediaStreamSource(stream).connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      let raf = 0;
      const tick = () => {
        analyser.getByteTimeDomainData(buf);
        let peak = 0;
        for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        setLevel(Math.min(1, peak / 100));
        raf = requestAnimationFrame(tick);
      };
      tick();
      stop.current = () => {
        cancelAnimationFrame(raf);
        stream.getTracks().forEach((t) => t.stop());
        void ctx.close();
        setLevel(null);
      };
    } catch (e) {
      setError(`Microphone unavailable: ${(e as Error).message}`);
    }
  }

  return (
    <Section title="Microphone">
      <div className="space-y-3 px-4 py-3">
        {level === null ? (
          <button className="btn-ghost w-full" onClick={start}>
            <Mic size={18} /> Test microphone
          </button>
        ) : (
          <>
            <div className="h-3 overflow-hidden rounded-full bg-surface-2">
              <div className="h-full bg-ok transition-[width] duration-75" style={{ width: `${Math.round(level * 100)}%` }} />
            </div>
            <p className="text-xs text-muted">Speak: the bar should move.</p>
            <button className="btn-ghost w-full" onClick={() => stop.current()}>
              Stop
            </button>
          </>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>
    </Section>
  );
}

/** Honest iOS guidance: what a web app can and cannot do there. */
function IosGuide() {
  const steps = installSteps();
  return (
    <Section title="iPhone and iPad: what to expect">
      <div className="space-y-3 px-4 py-3 text-sm">
        <ul className="list-disc space-y-1 pl-5 text-muted">
          {IOS_FACTS.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
        <p className="font-medium">Best settings</p>
        <ul className="list-disc space-y-1 pl-5">
          {IOS_TIPS.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
        {steps && (
          <>
            <p className="font-medium">Install to the Home Screen</p>
            <ol className="list-decimal space-y-1 pl-5">
              {steps.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ol>
          </>
        )}
      </div>
    </Section>
  );
}

type NetResult = { types: string[]; ms: number; healthMs: number | null; hint: string };

/** Pre-call network test: ICE candidate gathering (STUN/TURN reachability) and a round-trip to the server. */
function NetworkTest() {
  const [running, setRunning] = useState(false);
  const [res, setRes] = useState<NetResult | null>(null);

  async function run() {
    setRunning(true);
    setRes(null);
    const t0 = performance.now();
    let healthMs: number | null = null;
    try {
      const h0 = performance.now();
      const r = await fetch(apiUrl("/health"), { cache: "no-store" });
      if (r.ok) healthMs = Math.round(performance.now() - h0);
    } catch {
      /* leave null */
    }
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
    const list = ["host", "srflx", "relay"].filter((t) => types.has(t));
    const configured = phone.iceServers.length > 0;
    const hint = types.has("relay")
      ? "TURN works: calls can be relayed even through strict firewalls."
      : types.has("srflx")
        ? "UDP to the STUN server works. Direct audio should be fine."
        : configured
          ? "No reply from the STUN/TURN server. UDP may be blocked on this network: calls may connect with no audio."
          : "No STUN/TURN server configured, so only local addresses were found. That is fine when DialDeck is on the same network.";
    setRes({ types: list, ms: Math.round(performance.now() - t0), healthMs, hint });
    setRunning(false);
  }

  return (
    <Section title="Network test">
      <div className="space-y-3 px-4 py-3" aria-live="polite">
        <button className="btn-ghost w-full" disabled={running} onClick={() => void run()}>
          {running ? "Testing…" : "Test network"}
        </button>
        {res && (
          <div className="space-y-1 text-sm">
            <p>
              Test complete. Candidate types: <strong>{res.types.join(", ") || "none"}</strong> ({res.ms} ms)
            </p>
            <p>Round trip to DialDeck: {res.healthMs === null ? "failed" : `${res.healthMs} ms`}</p>
            <p className="text-muted">{res.hint}</p>
          </div>
        )}
      </div>
    </Section>
  );
}
