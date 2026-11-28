import { Delete, Grid3x3, MicOff, Pause, Phone, PhoneOff, Play, Mic } from "lucide-react";
import { useEffect, useState } from "react";
import Dialpad from "../components/Dialpad";
import FavoritesStrip, { FavoriteStar } from "../components/FavoritesStrip";
import { type Call, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

export default function PhonePage() {
  const call = usePhone((s) => s.call);
  return call && call.state !== "incoming" ? <InCall call={call} /> : <Dialer />;
}

/** Like a phone's field-test code: dial this and press call to open diagnostics. */
export const DIAG_CODE = "*3001#12345#*";

function Dialer() {
  const { profiles, activeProfileId, setActiveProfile, setPage } = useApp();
  const { reg, regError, recents } = usePhone();
  const [number, setNumber] = useState("");
  const usable = profiles.filter((p) => p.is_enabled);

  useEffect(() => {
    const pending = sessionStorage.getItem("dialdeck.dial");
    if (pending) {
      sessionStorage.removeItem("dialdeck.dial");
      setNumber(pending);
    }
  }, []);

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

  const lastDialled = recents.find((r) => r.direction === "out")?.remote ?? "";

  /** Call button: empty → bring back the last number (like iPhone); diag code → diagnostics. */
  const onCall = () => {
    if (number === DIAG_CODE) {
      setNumber("");
      setPage("diag");
      return;
    }
    if (!number) {
      setNumber(lastDialled);
      return;
    }
    void phone.dial(number);
  };
  const canCall = number === DIAG_CODE || (!number ? !!lastDialled : reg === "registered");

  return (
    <div className="mx-auto flex h-full max-w-sm flex-col px-4 pt-3 pb-4">
      {usable.length > 1 && (
        <select
          aria-label="Account"
          className="input mb-2 py-2 text-sm"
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

      {regError && <p className="mb-2 rounded-xl bg-danger/10 px-3 py-2 text-center text-sm text-danger">{regError}</p>}

      <FavoritesStrip />

      <div className="relative flex min-h-[4.5rem] flex-1 items-center justify-center">
        <input
          aria-label="Number"
          type="tel"
          inputMode="tel"
          placeholder="Enter a number"
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && canCall && onCall()}
          className="w-full bg-transparent px-10 text-center text-[clamp(1.6rem,8vw,2.4rem)] font-light tracking-wide outline-none placeholder:text-muted/60 placeholder:text-xl"
        />
        {number && number !== DIAG_CODE && <FavoriteStar number={number} className="absolute right-0" />}
      </div>

      <Dialpad onKey={(k) => setNumber((n) => n + k)} />

      <div className="mx-auto mt-5 grid w-full max-w-[19rem] grid-cols-3 items-center gap-x-6">
        <span />
        <button
          aria-label="Call"
          disabled={!canCall}
          onClick={onCall}
          className="mx-auto flex aspect-square w-full max-w-[4.75rem] items-center justify-center rounded-full bg-ok text-white shadow-lg transition active:scale-95 disabled:opacity-40"
        >
          <Phone size={30} fill="currentColor" />
        </button>
        {number && (
          <button
            aria-label="Delete"
            onClick={() => setNumber((n) => n.slice(0, -1))}
            onContextMenu={(e) => {
              e.preventDefault();
              setNumber("");
            }}
            className="mx-auto p-3 text-muted active:text-text"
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

function InCall({ call }: { call: Call }) {
  const timer = useTimer(call.startedAt);
  const [pad, setPad] = useState(false);
  const [digits, setDigits] = useState("");

  const status =
    call.state === "ended"
      ? call.endReason || "Call ended"
      : call.state === "dialing"
        ? "Calling…"
        : call.state === "ringing"
          ? "Ringing…"
          : call.held
            ? `On hold · ${timer}`
            : timer;

  return (
    <div className="flex h-full flex-col bg-gradient-to-b from-slate-800 to-slate-950 px-6 pt-8 pb-6 text-white">
      <div className="text-center">
        <div className="truncate text-3xl font-light">{call.remoteName || call.remote}</div>
        {call.remoteName && <div className="mt-1 text-white/60">{call.remote}</div>}
        <div className={`mt-2 tabular-nums ${call.state === "ended" && call.endReason ? "text-red-300" : "text-white/70"}`}>{status}</div>
        {pad && <div className="mt-2 h-7 truncate font-mono text-xl tracking-widest">{digits}</div>}
      </div>

      <div className="flex flex-1 items-center justify-center py-4">
        {pad ? (
          <Dialpad
            dark
            onKey={(k) => {
              setDigits((d) => d + k);
              phone.sendDtmf(k);
            }}
          />
        ) : (
          <div className="grid w-full max-w-[19rem] grid-cols-3 gap-6">
            <Ctl label={call.muted ? "Unmute" : "Mute"} active={call.muted} onClick={() => phone.toggleMute()} disabled={call.state !== "active"}>
              {call.muted ? <MicOff /> : <Mic />}
            </Ctl>
            <Ctl label="Keypad" onClick={() => setPad(true)} disabled={call.state !== "active"}>
              <Grid3x3 />
            </Ctl>
            <Ctl label={call.held ? "Resume" : "Hold"} active={call.held} onClick={() => void phone.toggleHold()} disabled={call.state !== "active"}>
              {call.held ? <Play /> : <Pause />}
            </Ctl>
          </div>
        )}
      </div>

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
    </div>
  );
}

function Ctl({
  label,
  active,
  disabled,
  onClick,
  children,
}: {
  label: string;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button onClick={onClick} disabled={disabled} className="flex flex-col items-center gap-2 disabled:opacity-40">
      <span
        className={`flex aspect-square w-full max-w-[4.5rem] items-center justify-center rounded-full transition active:scale-95 ${active ? "bg-white text-slate-900" : "bg-white/15"}`}
      >
        {children}
      </span>
      <span className="text-xs text-white/80">{label}</span>
    </button>
  );
}
