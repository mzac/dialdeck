import { Mic } from "lucide-react";
import { SubPageHeader } from "../components/settings/ui";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import MicTestRecorder from "../components/MicTestRecorder";
import NetworkTest from "../components/NetworkTest";
import RingCheck, { takeRingCheckRequest } from "../components/RingCheck";
import { IOS_FACTS, IOS_TIPS, installSteps, isIOS } from "../lib/platform";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { getLanguage, tRich, useT } from "../lib/i18n";
import Ltr from "../components/Ltr";

/** Built-in loopback extension (render.ECHO_TEST_EXTEN): answered and echoed by DialDeck itself, never sent to the PBX. */
const ECHO_TEST_EXTEN = "*7979";

type Stats = Awaited<ReturnType<typeof phone.stats>>;

/** Opened by dialling *3001#12345#*. Everything you'd want when a call has no audio. */
export default function Diagnostics() {
  const t = useT();
  const { user, setPage, prevPage, backToSettings, status, activeProfileId, profiles, loadStatus } = useApp();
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
    [t("admin.status.server"), status?.asterisk ?? "…"],
    [t("diag.page.browserToApp"), `${reg}${regError ? ` · ${regError}` : ""}`],
    [t("diag.page.websocket"), `${phone.uaConnected ? t("diag.page.open") : t("diag.page.closed")} · ${phone.wsUrl || "-"}`],
    [t("diag.page.appToPbx"), upstream ? t("diag.page.upstream", { state: upstream.upstream, n: upstream.browsers }) : "-"],
    [
      t("diag.page.account"),
      profile
        ? `${profile.username}@${profile.server_host}${profile.server_port_explicit === false ? "" : `:${profile.server_port}`}/${profile.transport}`
        : t("diag.page.none"),
    ],
    ...(upstream?.srv ? [[t("diag.page.srvLabel"), t("diag.srv", { target: upstream.srv.target, port: upstream.srv.port })] as [string, string]] : []),
    [t("diag.page.codecs"), profile?.codecs.join(", ") ?? "-"],
    [t("diag.page.ice"), phone.iceServers.map((s) => String(s.urls)).join(", ") || t("diag.page.iceNone")],
    [t("diag.page.secure"), window.isSecureContext ? t("diag.page.yes") : t("diag.page.insecure")],
    [t("about.version"), version || "…"],
    [t("diag.page.browser"), navigator.userAgent],
  ];

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 pb-10">
      <SubPageHeader title={t("settings.row.diag")} onBack={() => (prevPage === "settings" ? backToSettings() : setPage(prevPage && prevPage !== "diag" ? prevPage : "phone"))} />

      {user?.role === "admin" && (
        <button className="btn-ghost w-full" onClick={() => setPage("logs")}>
          {t("diag.page.logs")}
        </button>
      )}

      {ringFor === null ? (
        <button className="btn-ghost w-full" onClick={() => setRingFor("")}>
          {t("diag.page.whyNoRing")}
        </button>
      ) : (
        <RingCheck remote={ringFor} />
      )}

      {isIOS() && <IosGuide />}

      <Section title={t("diag.page.connection")}>
        {rows.map(([k, v]) => (
          <Row key={k} k={k} v={v} />
        ))}
      </Section>

      <Section title={call ? t("diag.page.liveCallWith", { remote: call.remote, state: call.state }) : t("diag.page.liveCall")}>
        {stats ? (
          <>
            <Row k={t("diag.page.codecBrowser")} v={stats.codec || "-"} />
            <Row k={t("diag.page.sentRecv")} v={`${kb(stats.bytesSent)} / ${kb(stats.bytesReceived)}`} />
            <Row
              k={t("diag.page.packets")}
              v={`${stats.packetsReceived} / ${stats.packetsLost}${stats.packetsReceived ? ` (${((stats.packetsLost / (stats.packetsReceived + stats.packetsLost)) * 100).toFixed(1)}%)` : ""}`}
            />
            <Row k={t("diag.page.jitter")} v={`${stats.jitterMs} ms / ${stats.rttMs} ms`} />
            <Row k={t("diag.page.mediaPath")} v={`${stats.localCandidate || "?"} → ${stats.remoteCandidate || "?"}`} />
            {stats.bytesReceived === 0 && <p className="px-4 py-2 text-sm text-warn">{t("diag.page.noAudio")}</p>}
          </>
        ) : (
          <p className="px-4 py-3 text-sm text-muted">{t("diag.page.noCall")}</p>
        )}
      </Section>

      <MicTest />

      <MicTestRecorder />

      <NetworkTest />

      <Section title={t("diag.page.echoTitle")}>
        <div className="space-y-3 px-4 py-3">
          <button
            className="btn-ghost w-full"
            disabled={!!call || reg !== "registered"}
            onClick={() => {
              setPage("phone");
              void phone.dial(ECHO_TEST_EXTEN);
            }}
          >
            {t("diag.page.echoBtn")}
          </button>
          <p className="text-xs text-muted">
            {t("diag.page.echoHelp")}
          </p>
          <p className="text-xs text-muted">
            {tRich("diag.page.echoPbx", { pbx: <Ltr as="code">*43</Ltr>, own: <Ltr as="code">{ECHO_TEST_EXTEN}</Ltr> })}
          </p>
        </div>
      </Section>

      <Section title={t("diag.page.events")}>
        <div className="max-h-64 overflow-y-auto px-4 py-2 font-mono text-xs">
          {log.length === 0 && <p className="text-muted">{t("diag.page.nothing")}</p>}
          {[...log].reverse().map((e, i) => (
            <div key={i} className="py-0.5">
              <span className="text-muted">{new Date(e.t).toLocaleTimeString(getLanguage())}</span> {e.msg}
            </div>
          ))}
        </div>
      </Section>

      <div className="flex gap-3">
        <button className="btn-ghost flex-1" onClick={() => activeProfileId && void phone.connect(activeProfileId, true)}>
          {t("diag.page.reregister")}
        </button>
        <button
          className="btn-ghost flex-1"
          onClick={() => {
            const text = [...rows.map(([k, v]) => `${k}: ${v}`), "", ...log.map((e) => `${new Date(e.t).toISOString()} ${e.msg}`)].join("\n");
            void navigator.clipboard?.writeText(text);
          }}
        >
          {t("diag.page.copyReport")}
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
  const t = useT();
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
      setError(t("diag.rec.error", { error: (e as Error).message }));
    }
  }

  return (
    <Section title={t("settings.audio.mic")}>
      <div className="space-y-3 px-4 py-3">
        {level === null ? (
          <button className="btn-ghost w-full" onClick={start}>
            <Mic size={18} aria-hidden="true" /> {t("settings.mic.test")}
          </button>
        ) : (
          <>
            <div className="h-3 overflow-hidden rounded-full bg-surface-2">
              <div className="h-full bg-ok transition-[width] duration-75" style={{ width: `${Math.round(level * 100)}%` }} />
            </div>
            <p className="text-xs text-muted">{t("diag.page.speak")}</p>
            <button className="btn-ghost w-full" onClick={() => stop.current()}>
              {t("diag.page.stop")}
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
  const t = useT();
  const steps = installSteps();
  return (
    <Section title={t("diag.page.iosTitle")}>
      <div className="space-y-3 px-4 py-3 text-sm">
        <ul className="list-disc space-y-1 ps-5 text-muted">
          {IOS_FACTS.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
        <p className="font-medium">{t("diag.page.iosBest")}</p>
        <ul className="list-disc space-y-1 ps-5">
          {IOS_TIPS.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
        {steps && (
          <>
            <p className="font-medium">{t("diag.page.iosInstall")}</p>
            <ol className="list-decimal space-y-1 ps-5">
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
