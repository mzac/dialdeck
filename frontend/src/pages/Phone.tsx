import VoicemailButton from "../components/VoicemailButton";
import { Delete, Grid3x3, Mic, MicOff, Pause, Phone, PhoneForwarded, PhoneOff, Play, TriangleAlert, Video, VolumeX } from "lucide-react";
import TransferSheet from "../components/TransferSheet";
import { useEffect, useRef, useState } from "react";
import Dialpad from "../components/Dialpad";
import DesktopPane from "../components/DesktopPane";
import { displayName } from "../lib/contacts";
import FirstRunChecklist from "../components/FirstRunChecklist";
import FavoritesStrip, { FavoriteStar } from "../components/FavoritesStrip";
import { canCallNow, DIAG_CODE, lastDialled, pressCall, upstreamState, useDialer } from "../lib/dialer";
import { useMicCheck } from "../lib/mic";
import { canVideo } from "../lib/videoDevices";
import VideoStage, { INCALL_ROOT_ID, VideoControls } from "../components/VideoStage";
import { type Call, cleanNumber, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

export { DIAG_CODE };

export default function PhonePage() {
  const call = usePhone((s) => s.call);
  if (call && call.state !== "incoming") return <InCall call={call} />;
  // Desktop: dialer on the left, favorites + recent calls on the right. Phones just get the dialer.
  return (
    <div className="mx-auto h-full md:flex md:max-w-4xl md:gap-8 md:px-4">
      <div className="h-full min-w-0 md:w-96 md:shrink-0">
        <Dialer />
      </div>
      <DesktopPane />
    </div>
  );
}

function Banner({ tone = "danger", children }: { tone?: "danger" | "warn"; children: React.ReactNode }) {
  const cls = tone === "danger" ? "bg-danger/10 text-danger" : "bg-warn/15 text-warn";
  return <div className={`mb-2 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 rounded-xl px-3 py-2 text-center text-sm ${cls}`}>{children}</div>;
}

function Dialer() {
  const { profiles, activeProfileId, setActiveProfile, setPage, status } = useApp();
  const { reg, regError } = usePhone();
  const videoLine = usePhone((s) => activeProfileId !== null && !!s.videoByProfile[activeProfileId]) && canVideo();
  const { number, setNumber } = useDialer();
  const usable = profiles.filter((p) => p.is_enabled);
  const mic = useMicCheck(reg === "registered");
  const holdTimer = useRef<number | null>(null);
  const longPressed = useRef(false);

  useEffect(() => {
    const pending = sessionStorage.getItem("dialdeck.dial");
    if (pending) {
      sessionStorage.removeItem("dialdeck.dial");
      setNumber(pending);
    }
  }, [setNumber]);

  if (usable.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
        <Phone size={48} className="text-muted" />
        <div>
          <h2 className="text-lg font-semibold">Add your SIP account</h2>
          <p className="mt-1 text-sm text-muted">Enter the extension or provider account you want this phone to use.</p>
        </div>
        <button
          className="btn-primary"
          onClick={() => {
            useApp.setState({ openNewProfile: true });
            setPage("profiles");
          }}
        >
          Add account
        </button>
      </div>
    );
  }

  void status; // re-render when the PBX state changes
  const upstream = upstreamState();
  const canCall = canCallNow(number);
  const lastNumber = lastDialled();

  // iOS never fires contextmenu on long-press, so time the press ourselves.
  const delDown = () => {
    longPressed.current = false;
    holdTimer.current = window.setTimeout(() => {
      longPressed.current = true;
      setNumber("");
    }, 500);
  };
  const delUp = () => {
    if (holdTimer.current) clearTimeout(holdTimer.current);
    holdTimer.current = null;
  };

  return (
    <div className="mx-auto flex h-full max-w-sm flex-col px-4 pt-3 pb-4">
      <div className="mb-2 flex items-center gap-2">
      {usable.length > 1 && (
        <select
          aria-label="Account"
          className="input min-w-0 flex-1 py-2 text-sm"
          value={activeProfileId ?? ""}
          onChange={(e) => setActiveProfile(Number(e.target.value))}
        >
          {usable.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label} · {p.username}
            </option>
          ))}
        </select>
      )}
        <VoicemailButton profileId={activeProfileId} className="ml-auto shrink-0" />
      </div>

      {regError && <p className="mb-2 rounded-xl bg-danger/10 px-3 py-2 text-center text-sm text-danger">{regError}</p>}

      {(mic.status === "blocked" || mic.status === "insecure") && (
        <Banner tone="warn">
          <span>
            {mic.status === "insecure"
              ? "Needs HTTPS: the microphone only works on secure pages"
              : "Microphone blocked: allow it in your browser settings"}
          </span>
          {mic.status === "blocked" && (
            <button className="font-semibold underline" onClick={() => void mic.allow()}>
              Allow
            </button>
          )}
          {mic.error && <span className="basis-full text-xs">{mic.error}</span>}
        </Banner>
      )}

      {reg === "registered" && upstream === "rejected" && (
        <Banner>
          <span>PBX refused this account's password</span>
          <button className="font-semibold underline" onClick={() => setPage("profiles")}>
            Edit account
          </button>
        </Banner>
      )}
      {reg === "registered" && upstream === "down" && <Banner tone="warn">Not connected to your PBX</Banner>}

      <FirstRunChecklist />
      <FavoritesStrip />

      <div className="relative flex min-h-[4.5rem] flex-1 items-center justify-center">
        <input
          aria-label="Number"
          type="tel"
          inputMode="tel"
          placeholder="Enter a number"
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          onPaste={(e) => {
            const n = cleanNumber(e.clipboardData.getData("text"));
            if (!n) return;
            e.preventDefault();
            setNumber(n);
          }}
          onKeyDown={(e) => e.key === "Enter" && canCall && pressCall()}
          className="w-full bg-transparent px-10 text-center text-[clamp(1.6rem,8vw,2.4rem)] font-light tracking-wide outline-none placeholder:text-muted/60 placeholder:text-xl"
        />
        {number && number !== DIAG_CODE && <FavoriteStar number={number} className="absolute right-0" />}
      </div>

      <Dialpad onKey={(k) => setNumber((n) => n + k)} />

      <div className="mx-auto mt-5 grid w-full max-w-[19rem] grid-cols-3 items-center gap-x-6">
        {videoLine ? (
          <button
            aria-label="Video call"
            title="Video call"
            disabled={!canCall || !number || number === DIAG_CODE}
            onClick={() => {
              setNumber("");
              void phone.dial(number, undefined, { video: true });
            }}
            className="mx-auto flex aspect-square w-14 items-center justify-center rounded-full bg-ok/15 text-ok transition active:scale-95 disabled:opacity-40"
          >
            <Video size={24} />
          </button>
        ) : (
          <span />
        )}
        <button
          aria-label="Call"
          title={!number && lastNumber ? `Redial ${lastNumber}` : undefined}
          disabled={!canCall}
          onClick={pressCall}
          className="mx-auto flex aspect-square w-full max-w-[4.75rem] items-center justify-center rounded-full bg-ok text-white shadow-lg transition active:scale-95 disabled:opacity-40"
        >
          <Phone size={30} fill="currentColor" />
        </button>
        {number && (
          <button
            aria-label="Delete"
            onPointerDown={delDown}
            onPointerUp={delUp}
            onPointerCancel={delUp}
            onPointerLeave={delUp}
            onClick={() => {
              if (longPressed.current) longPressed.current = false;
              else setNumber((n) => n.slice(0, -1));
            }}
            onContextMenu={(e) => e.preventDefault()}
            className="mx-auto touch-manipulation p-3 text-muted select-none active:text-text"
          >
            <Delete size={26} />
          </button>
        )}
      </div>
    </div>
  );
}

function useTimer(startedAt: number | null) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!startedAt) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [startedAt]);
  if (!startedAt) return "";
  const s = Math.max(0, Math.floor((now - startedAt) / 1000));
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(h ? 2 : 1, "0");
  return `${h ? h + ":" : ""}${mm}:${String(s % 60).padStart(2, "0")}`;
}

/** Poll media stats while a call is active: a quality dot, and a hint when no audio arrives. */
function useCallQuality(call: Call) {
  const [q, setQ] = useState<{ quality: "good" | "fair" | "poor" | null; noAudio: boolean }>({ quality: null, noAudio: false });
  const active = call.state === "active";
  const startedAt = call.startedAt;
  const held = call.held;
  useEffect(() => {
    if (!active) {
      setQ({ quality: null, noAudio: false });
      return;
    }
    let alive = true;
    const poll = async () => {
      const s = await phone.stats().catch(() => null);
      if (!alive || !s) return;
      const total = s.packetsReceived + s.packetsLost;
      const loss = total > 0 ? (s.packetsLost / total) * 100 : 0;
      const quality = loss < 2 && s.jitterMs < 30 ? "good" : loss < 5 && s.jitterMs < 60 ? "fair" : "poor";
      const noAudio = !held && s.bytesReceived === 0 && Date.now() - (startedAt ?? Date.now()) >= 5000;
      setQ({ quality: total > 0 ? quality : null, noAudio });
    };
    const t = window.setInterval(() => void poll(), 2000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [active, startedAt, held]);
  return q;
}

function InCall({ call }: { call: Call }) {
  const timer = useTimer(call.startedAt);
  const [pad, setPad] = useState(false);
  const [digits, setDigits] = useState("");
  const [xfer, setXfer] = useState(false);
  const setPage = useApp((s) => s.setPage);
  const multi = useApp((s) => s.profiles.filter((p) => p.is_enabled).length > 1);
  const { quality, noAudio } = useCallQuality(call);
  const failed = call.state === "ended" && !!call.endReason;

  const name = displayName(call.remote, call.remoteName);
  const status =
    call.state === "ended"
      ? call.endReason || "Call ended"
      : call.state === "dialing"
        ? "Calling…"
        : call.state === "ringing"
          ? "Ringing…"
          : call.held
            ? "On hold"
            : "";
  const dot = quality === "good" ? "bg-green-400" : quality === "fair" ? "bg-yellow-400" : "bg-red-400";

  return (
    <div id={INCALL_ROOT_ID} className="relative h-full overflow-hidden bg-gradient-to-b from-slate-800 to-slate-950 text-white">
      <VideoStage call={call} />
      <div className="relative z-10 flex h-full flex-col px-6 pt-8 pb-6">
      <div className="text-center">
        <div className="truncate text-3xl font-light">{name || call.remote}</div>
        {name && name !== call.remote && <div className="mt-1 text-white/60">{call.remote}</div>}
        {multi && call.line && (
          <div className="mt-1 text-sm text-white/50">
            {call.direction === "in" ? "to" : "via"} {call.line}
          </div>
        )}
        <div className={`mt-2 flex items-center justify-center gap-2 tabular-nums ${failed ? "text-red-300" : "text-white/70"}`}>
          {failed && <TriangleAlert size={16} />}
          {/* State changes are announced; the ticking timer is not. */}
          <span aria-live="polite">{status}{call.state === "active" && !call.held && <span className="sr-only">Connected</span>}</span>
          {call.state === "active" && <span>{call.held ? ` · ${timer}` : timer}</span>}
          {quality && (
            <span
              role="img"
              aria-label={`Call quality: ${quality}`}
              title={`Call quality: ${quality}`}
              className={`h-2.5 w-2.5 rounded-full ${dot}`}
            />
          )}
        </div>
        {noAudio && (
          <button
            onClick={() => setPage("diag")}
            className="mx-auto mt-3 flex items-center gap-2 rounded-xl bg-amber-400/20 px-3 py-2 text-sm text-amber-200"
          >
            <VolumeX size={16} /> No audio from the other side. Tap for diagnostics
          </button>
        )}
        {pad && <div className="mt-2 h-7 truncate font-mono text-xl tracking-widest">{digits}</div>}
      </div>

      <div className="flex flex-1 items-center justify-center py-4">
        {failed ? null : pad ? (
          <Dialpad
            dark
            onKey={(k) => {
              setDigits((d) => d + k);
              phone.sendDtmf(k);
            }}
          />
        ) : (
          <div className="grid w-full max-w-[19rem] grid-cols-3 gap-6">
            <Ctl label={call.muted ? "Unmute" : "Mute"} active={call.muted} toggle onClick={() => phone.toggleMute()} disabled={call.state !== "active"}>
              {call.muted ? <MicOff /> : <Mic />}
            </Ctl>
            <Ctl label="Keypad" onClick={() => setPad(true)} disabled={call.state !== "active"}>
              <Grid3x3 />
            </Ctl>
            <Ctl label={call.held ? "Resume" : "Hold"} active={call.held} toggle onClick={() => void phone.toggleHold()} disabled={call.state !== "active"}>
              {call.held ? <Play /> : <Pause />}
            </Ctl>
            <span />
            <Ctl label="Transfer" onClick={() => setXfer(true)} disabled={call.state !== "active"}>
              <PhoneForwarded />
            </Ctl>
          </div>
        )}
      </div>

      {!failed && !pad && <VideoControls call={call} />}

      {xfer && (
        <TransferSheet
          onTransfer={async (n) => {
            await phone.transfer(n);
            setXfer(false);
          }}
          onClose={() => setXfer(false)}
        />
      )}
      {failed ? (
        <div className="mx-auto flex w-full max-w-xs gap-3">
          <button className="btn flex-1 bg-white/15 text-white" onClick={() => phone.dismissCall()}>
            Close
          </button>
          <button className="btn flex-1 bg-green-500 text-white" onClick={() => phone.redial()}>
            <Phone size={18} fill="currentColor" /> Call again
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-3 items-center">
          <span />
          <button
            aria-label="Hang up"
            onClick={() => phone.hangup()}
            disabled={call.state === "ended"}
            className="mx-auto flex h-[4.75rem] w-[4.75rem] items-center justify-center rounded-full bg-red-500 shadow-lg transition active:scale-95 disabled:opacity-50"
          >
            <PhoneOff size={30} />
          </button>
          {pad && (
            <button className="mx-auto text-sm text-white/80" onClick={() => setPad(false)}>
              Hide
            </button>
          )}
        </div>
      )}
      </div>
    </div>
  );
}

function Ctl({
  label,
  active,
  toggle,
  disabled,
  onClick,
  children,
}: {
  label: string;
  active?: boolean;
  toggle?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button onClick={onClick} disabled={disabled} aria-pressed={toggle ? !!active : undefined} className="flex flex-col items-center gap-2 disabled:opacity-40">
      <span
        className={`flex aspect-square w-full max-w-[4.5rem] items-center justify-center rounded-full transition active:scale-95 ${active ? "bg-white text-slate-900" : "bg-white/15"}`}
      >
        {children}
      </span>
      <span className="text-xs text-white/80">{label}</span>
    </button>
  );
}
