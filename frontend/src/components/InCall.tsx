import { haptic } from "../lib/haptics";
import { Grid3x3, Mic, MicOff, Pause, Phone, PhoneForwarded, PhoneOff, Play, StickyNote, TriangleAlert, UserPlus, Volume2, VolumeX, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import Dialpad from "./Dialpad";
import FeatureStrip from "./FeatureStrip";
import TransferSheet from "./TransferSheet";
import CallList from "./CallList";
import { PopOutButton } from "./MiniCallWindow";
import AudioUx from "./MuteReminder"; // D3: mic meter, push-to-talk chip, muted reminder
import VideoStage, { INCALL_ROOT_ID, VideoControls } from "./VideoStage";
import InCallContactCard from "./InCallContactCard";
import { displayName } from "../lib/contacts";
import { toneMs } from "../phone/dtmf";
import { type Call, cleanNumber, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { installInCallTools } from "../lib/callSession";
import { canPickOutput, getDevice, setDevice } from "../lib/audioDevices";
import { getInCallPrefs, getNote, needsHangupConfirm, setNote } from "../lib/incallPrefs";
import { useT } from "../lib/i18n";

export function useTimer(startedAt: number | null) {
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
export function useCallQuality(call: Call) {
  const [q, setQ] = useState<{ quality: "good" | "fair" | "poor" | null; noAudio: boolean }>({ quality: null, noAudio: false });
  const active = call.state === "active";
  const startedAt = call.startedAt;
  const held = call.held;
  const callId = call.id;
  useEffect(() => {
    if (!active) {
      setQ({ quality: null, noAudio: false });
      return;
    }
    let alive = true;
    const poll = async () => {
      const s = await phone.stats(callId).catch(() => null);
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
  }, [active, startedAt, held, callId]);
  return q;
}

export default function InCall({ call }: { call: Call }) {
  const t = useT();
  const timer = useTimer(call.startedAt);
  const [pad, setPad] = useState(false);
  const digits = call.dtmfSent ?? ""; // #67: every tone sent on this call, incl. post-dial digits
  const [xfer, setXfer] = useState(false);
  const [adding, setAdding] = useState(false);
  const allCalls = usePhone((s) => s.calls);
  const merged = usePhone((s) => !!s.conference);
  const liveCalls = useMemo(() => allCalls.filter((c) => c.state !== "incoming" && c.state !== "ended"), [allCalls]);
  const setPage = useApp((s) => s.setPage);
  const multi = useApp((s) => s.profiles.filter((p) => p.is_enabled).length > 1);
  const { quality, noAudio } = useCallQuality(call);
  const failed = call.state === "ended" && !!call.endReason;
  const [card, setCard] = useState(false);
  const [confirmEnd, setConfirmEnd] = useState<{ held: boolean; minutes: number } | null>(null);
  const [speaker, setSpeaker] = useState(false);
  const [notesOpen, setNotesOpen] = useState(() => getNote(call.id) !== "");
  const [, bump] = useState(0);
  const note = getNote(call.id);
  useEffect(() => {
    installInCallTools();
  }, []);
  const hangUp = () => {
    haptic("success");
    if (merged) liveCalls.forEach((c) => phone.hangup(c.id)); // leaves the whole conference
    else phone.hangup();
  };
  const tryHangUp = () => {
    const elapsed = call.startedAt ? (Date.now() - call.startedAt) / 1000 : 0;
    const held = allCalls.some((c) => c.held && c.state !== "ended");
    if (needsHangupConfirm(getInCallPrefs(), elapsed, held)) setConfirmEnd({ held, minutes: Math.floor(elapsed / 60) });
    else hangUp();
  };

  const name = displayName(call.remote, call.remoteName);
  const status =
    call.state === "ended"
      ? call.endReason || t("call.ended")
      : call.state === "dialing"
        ? t("call.calling")
        : call.state === "ringing"
          ? t("call.ringing")
          : call.held
            ? t("call.onHold")
            : call.remoteHeld
              ? t("call.onHoldByThem")
              : "";
  const addCall = async () => {
    if (await phone.ensureHeld(call.id)) setAdding(true); // "Add call" holds the current call first
  };
  const cancelAdd = () => {
    setAdding(false);
    void phone.toggleHold(call.id); // back to the call we left
  };
  const dot = quality === "good" ? "bg-green-400" : quality === "fair" ? "bg-yellow-400" : "bg-red-400";

  return (
    <div id={INCALL_ROOT_ID} className="relative h-full overflow-hidden bg-gradient-to-b from-slate-800 to-slate-950 text-white">
      <VideoStage call={call} />
      <div className="relative z-10 flex h-full flex-col px-6 pt-8 pb-6">
      <div className="text-center">
        {call.remote ? (
          <button aria-label={t("incall.contactOpen", { name: name || call.remote })} className="max-w-full truncate text-3xl font-light" onClick={() => setCard(true)}>
            {name || call.remote}
          </button>
        ) : (
          <div className="truncate text-3xl font-light">{name}</div>
        )}
        {name && name !== call.remote && <div className="mt-1 text-white/60">{call.remote}</div>}
        {multi && call.line && (
          <div className="mt-1 text-sm text-white/50">
            {call.direction === "in" ? t("call.lineTo") : t("call.lineVia")} {call.line}
          </div>
        )}
        <div className={`mt-2 flex items-center justify-center gap-2 tabular-nums ${failed ? "text-red-300" : "text-white/70"}`}>
          {failed && <TriangleAlert size={16} />}
          {/* State changes are announced; the ticking timer is not. */}
          <span aria-live="polite">{status}{call.state === "active" && !call.held && <span className="sr-only">{t("call.connected")}</span>}</span>
          {call.state === "active" && <span>{call.held ? ` · ${timer}` : timer}</span>}
          {quality && (
            <span
              role="img"
              aria-label={t("call.quality", { quality })}
              title={t("call.quality", { quality })}
              className={`h-2.5 w-2.5 rounded-full ${dot}`}
            />
          )}
        </div>
        {call.reconnecting && (
          <div role="status" aria-label={t("call.reconnectingLabel")} className="mx-auto mt-3 flex items-center justify-center gap-2 rounded-xl bg-amber-400/20 px-3 py-2 text-sm text-amber-200">
            <span className="h-3 w-3 animate-spin rounded-full border-2 border-amber-200 border-t-transparent" aria-hidden="true" /> {t("call.reconnecting")}
          </div>
        )}
        {call.weak && !call.reconnecting && call.state === "active" && (
          <div role="status" aria-label={t("call.weakLabel")} className="mx-auto mt-3 flex items-center justify-center gap-2 rounded-xl bg-amber-400/20 px-3 py-2 text-sm text-amber-200">
            <TriangleAlert size={16} /> {t("call.weakBody")}
          </div>
        )}
        {failed && call.endHint && <div className="mt-1 text-center text-xs text-white/60">{call.endHint}</div>}
        {liveCalls.length === 2 && !failed && <CallList calls={liveCalls} focusId={call.id} multiLine={multi} />}
        {noAudio && (
          <button
            onClick={() => setPage("diag")}
            className="mx-auto mt-3 flex items-center gap-2 rounded-xl bg-amber-400/20 px-3 py-2 text-sm text-amber-200"
          >
            <VolumeX size={16} /> No audio from the other side. Tap for diagnostics
          </button>
        )}
        {!failed && !pad && <AudioUx call={call} />}{/* D3 hook */}
        {call.postDialWait && !failed && (
          <button
            aria-label={`Send tones ${call.postDialWait}`}
            onClick={() => phone.confirmPostDial(call.id)}
            className="mx-auto mt-3 block rounded-xl bg-white/15 px-4 py-2 text-sm font-semibold active:bg-white/25"
          >
            Send {call.postDialWait}
          </button>
        )}
        {call.state === "active" && !failed && !pad && (
          <div className="mx-auto mt-3 w-full max-w-xs">
            <button className="mx-auto flex items-center gap-1.5 text-sm text-white/70" aria-expanded={notesOpen} onClick={() => setNotesOpen((o) => !o)}>
              <StickyNote size={14} /> {notesOpen ? t("incall.hideNotes") : t("incall.showNotes")}
              {!notesOpen && note && <span className="h-1.5 w-1.5 rounded-full bg-white/70" aria-hidden="true" />}
            </button>
            {notesOpen && (
              <textarea
                aria-label={t("incall.notes")}
                placeholder={t("incall.notesPlaceholder")}
                maxLength={1000}
                rows={3}
                value={note}
                onChange={(e) => {
                  setNote(call.id, e.target.value);
                  bump((n) => n + 1);
                }}
                className="mt-2 w-full resize-none rounded-xl bg-white/10 px-3 py-2 text-start text-sm text-white outline-none placeholder:text-white/40"
              />
            )}
          </div>
        )}
        {pad && (
          <div aria-label="Sent tones" role="status" className="mt-2 h-7 truncate font-mono text-xl tracking-widest">
            {digits}
          </div>
        )}
      </div>

      <div className={`flex flex-1 items-center justify-center py-4 transition-opacity ${call.reconnecting ? "pointer-events-none opacity-40" : ""}`} aria-busy={call.reconnecting || undefined}>
        {failed ? null : pad ? (
          <Dialpad
            dark
            // holding a key sends a long tone for as long as it is held (100-2000 ms); a tap keeps the normal length
            holdTone={(k, ms) => phone.sendDtmf(k, ms >= 300 ? { durationMs: toneMs(ms) } : {})}
            onKey={(k) => phone.sendDtmf(k)}
          />
        ) : (
          <div className="grid w-full max-w-[19rem] grid-cols-3 gap-6">
            <Ctl label={call.muted ? t("call.unmute") : t("call.mute")} active={call.muted} toggle onClick={() => phone.toggleMute()} disabled={call.state !== "active"}>
              {call.muted ? <MicOff /> : <Mic />}
            </Ctl>
            <Ctl label={t("call.keypad")} onClick={() => setPad(true)} disabled={call.state !== "active"}>
              <Grid3x3 />
            </Ctl>
            <Ctl label={call.held ? t("call.resume") : t("call.hold")} active={call.held} prominent={call.held && liveCalls.length < 2} toggle onClick={() => void phone.toggleHold()} disabled={call.state !== "active" || merged}>
              {call.held ? <Play /> : <Pause />}
            </Ctl>
            <Ctl label={t("call.addCall")} onClick={() => void addCall()} disabled={call.state !== "active" || liveCalls.length >= 2 || merged}>
              <UserPlus />
            </Ctl>
            <Ctl label={t("call.transfer")} onClick={() => setXfer(true)} disabled={call.state !== "active" || merged}>
              <PhoneForwarded />
            </Ctl>
            {speakerSupported() && (
              <Ctl label={t("incall.speaker")} onClick={() => setSpeaker(true)}>
                <Volume2 />
              </Ctl>
            )}
          </div>
        )}
      </div>

      {!failed && !pad && !merged && <VideoControls call={call} />}
      {!failed && !pad && call.state === "active" && <FeatureStrip where="incall" call={call} />}

      {card && call.remote && <InCallContactCard number={call.remote} name={call.remoteName} onClose={() => setCard(false)} />}
      {speaker && <SpeakerSheet onClose={() => setSpeaker(false)} />}
      {confirmEnd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 px-6">
          <div role="alertdialog" aria-modal="true" aria-label={t("incall.confirmTitle")} className="w-full max-w-xs rounded-2xl bg-slate-800 p-5 text-white">
            <div className="text-lg font-medium">{t("incall.confirmTitle")}</div>
            <p className="mt-1 text-sm text-white/70">
              {confirmEnd.held ? t("incall.confirmHeld") : t("incall.confirmLong", { minutes: confirmEnd.minutes })}
            </p>
            <div className="mt-4 flex gap-3">
              <button className="btn flex-1 bg-white/15 text-white" onClick={() => setConfirmEnd(null)}>
                {t("incall.confirmKeep")}
              </button>
              <button
                className="btn flex-1 bg-red-500 text-white"
                onClick={() => {
                  setConfirmEnd(null);
                  hangUp();
                }}
              >
                {t("incall.confirmEnd")}
              </button>
            </div>
          </div>
        </div>
      )}
      {adding && call.state === "active" && <AddCallSheet call={call} onCancel={cancelAdd} onPlaced={() => setAdding(false)} />}
      {xfer && (
        <TransferSheet
          onTransfer={async (n, mode) => {
            if (mode === "consult") await phone.consult(n);
            else await phone.transfer(n);
            setXfer(false);
          }}
          onClose={() => setXfer(false)}
        />
      )}
      {failed ? (
        <div className="mx-auto flex w-full max-w-xs gap-3">
          <button className="btn flex-1 bg-white/15 text-white" onClick={() => phone.dismissCall()}>
            {t("common.close")}
          </button>
          <button className="btn flex-1 bg-green-500 text-white" onClick={() => phone.redial()}>
            <Phone size={18} fill="currentColor" /> {call.dropped ? t("call.callBack") : t("call.callAgain")}
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-3 items-center">
          <span className="justify-self-center">{!pad && <PopOutButton className="!bg-white/15 !text-white" />}</span>
          <button
            aria-label={t("call.hangUp")}
            onClick={tryHangUp}
            disabled={call.state === "ended"}
            className="mx-auto flex h-[4.75rem] w-[4.75rem] items-center justify-center rounded-full bg-red-500 shadow-lg transition active:scale-95 disabled:opacity-50"
          >
            <PhoneOff size={30} />
          </button>
          {pad && (
            <button className="mx-auto text-sm text-white/80" onClick={() => setPad(false)}>
              {t("call.hideKeypad")}
            </button>
          )}
        </div>
      )}
      </div>
    </div>
  );
}

/** #74: output picking needs setSinkId (Chromium) or selectAudioOutput; otherwise the button is hidden. */
const speakerSupported = () => canPickOutput() || (typeof navigator !== "undefined" && !!(navigator.mediaDevices as { selectAudioOutput?: unknown } | undefined)?.selectAudioOutput);

/** Bottom sheet: choose where the call audio plays. Applies at once (the engine re-routes every call). */
function SpeakerSheet({ onClose }: { onClose: () => void }) {
  const t = useT();
  const [outs, setOuts] = useState<MediaDeviceInfo[]>([]);
  const [cur, setCur] = useState(getDevice("speaker"));
  useEffect(() => {
    void navigator.mediaDevices?.enumerateDevices().then((d) => setOuts(d.filter((x) => x.kind === "audiooutput" && x.deviceId !== "default")));
  }, []);
  const pick = (id: string) => {
    setDevice("speaker", id);
    setCur(id);
  };
  const choose = async () => {
    const m = navigator.mediaDevices as { selectAudioOutput?: () => Promise<MediaDeviceInfo> };
    try {
      const d = await m.selectAudioOutput?.();
      if (d) pick(d.deviceId);
    } catch {
      /* dismissed */
    }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50">
      <button aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default" onClick={onClose} />
      <div role="dialog" aria-modal="true" aria-label={t("incall.speakerTitle")} className="relative w-full max-w-md rounded-t-2xl bg-slate-800 p-5 pb-8 text-white">
        <div className="mb-3 flex items-center justify-between">
          <div className="text-lg font-medium">{t("incall.speakerTitle")}</div>
          <button aria-label={t("incall.contactClose")} className="p-2 text-white/70" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <div className="space-y-1">
          {[{ deviceId: "", label: t("incall.speakerDefault") }, ...outs].map((d) => (
            <button key={d.deviceId} aria-pressed={cur === d.deviceId} className={`block w-full rounded-xl px-3 py-2.5 text-start text-sm ${cur === d.deviceId ? "bg-white text-slate-900" : "bg-white/10"}`} onClick={() => pick(d.deviceId)}>
              {d.label || d.deviceId.slice(0, 8)}
            </button>
          ))}
        </div>
        {outs.length === 0 && typeof (navigator.mediaDevices as { selectAudioOutput?: unknown })?.selectAudioOutput === "function" && (
          <button className="btn mt-3 w-full bg-white/15 text-white" onClick={() => void choose()}>
            {t("incall.speakerChoose")}
          </button>
        )}
      </div>
    </div>
  );
}

export function Ctl({
  label,
  active,
  prominent,
  toggle,
  disabled,
  onClick,
  children,
}: {
  label: string;
  active?: boolean;
  prominent?: boolean; // e.g. Resume on a held call
  toggle?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button onClick={onClick} disabled={disabled} aria-pressed={toggle ? !!active : undefined} className="flex flex-col items-center gap-2 disabled:opacity-40">
      <span
        className={`flex aspect-square w-full max-w-[4.5rem] items-center justify-center rounded-full transition active:scale-95 ${prominent ? "animate-pulse bg-green-500 text-white" : active ? "bg-white text-slate-900" : "bg-white/15"}`}
      >
        {children}
      </span>
      <span className="text-xs text-white/80">{label}</span>
    </button>
  );
}

/** "Add call": the current call is on hold; dial a second one (same line by default). Cancel resumes the held call. */
function AddCallSheet({ call, onCancel, onPlaced }: { call: Call; onCancel: () => void; onPlaced: () => void }) {
  const allProfiles = useApp((s) => s.profiles);
  const profiles = useMemo(() => allProfiles.filter((p) => p.is_enabled), [allProfiles]);
  const favorites = useApp((s) => s.favorites);
  const [number, setNumber] = useState("");
  const [line, setLine] = useState(call.profileId);
  const name = displayName(call.remote, call.remoteName) || call.remote;
  const go = (raw: string) => {
    const n = cleanNumber(raw);
    if (!n) return;
    onPlaced();
    void phone.dial(n, line);
  };
  return (
    <div className="fixed inset-0 z-40 flex flex-col overflow-y-auto bg-slate-950 px-6 pt-8 pb-6 text-white" role="dialog" aria-modal="true" aria-label="Add call">
      <div className="flex items-center justify-between">
        <div className="min-w-0 text-sm text-white/70">
          On hold: <span className="font-medium text-white">{name}</span>
        </div>
        <button aria-label="Cancel add call" className="p-2 text-white/70" onClick={onCancel}>
          <X size={22} />
        </button>
      </div>
      {profiles.length > 1 && (
        <select aria-label="Call from" className="mt-3 rounded-xl bg-white/10 px-3 py-2 text-sm text-white" value={line} onChange={(e) => setLine(Number(e.target.value))}>
          {profiles.map((p) => (
            <option key={p.id} value={p.id} className="text-black">
              {p.label} · {p.username}
            </option>
          ))}
        </select>
      )}
      <input
        aria-label="Add call number"
        type="tel"
        inputMode="tel"
        autoFocus
        placeholder="Number to call"
        value={number}
        onChange={(e) => setNumber(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && go(number)}
        className="mt-4 w-full bg-transparent text-center text-3xl font-light tracking-wide outline-none placeholder:text-xl placeholder:text-white/40"
      />
      {favorites.length > 0 && (
        <div className="mt-3 flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none]">
          {favorites.map((f) => (
            <button key={f.id} className="shrink-0 rounded-full bg-white/10 px-3 py-1.5 text-sm" onClick={() => go(f.number)}>
              {f.name}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-1 items-center justify-center py-3">
        <Dialpad dark onKey={(k) => setNumber((n) => n + k)} />
      </div>
      <button aria-label="Place second call" disabled={!cleanNumber(number)} onClick={() => go(number)} className="mx-auto flex h-[4.75rem] w-[4.75rem] items-center justify-center rounded-full bg-green-500 shadow-lg transition active:scale-95 disabled:opacity-40">
        <Phone size={30} fill="currentColor" />
      </button>
    </div>
  );
}
