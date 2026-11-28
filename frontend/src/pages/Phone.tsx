import { LineChip } from "../components/LineChip";
import VoicemailButton from "../components/VoicemailButton";
import { Check, Delete, Phone, Video, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import DialSuggestions, { CallBackChip, DialerHint, optionId, pickSuggestion, SUGGESTION_LIST_ID, useDialSuggestions } from "../components/DialSuggestions";
import { usePrimer, wasPrimed } from "../components/PermissionPrimer";
import EmergencyConfirm from "../components/EmergencyConfirm";
import { useEmergencyConfirm } from "../lib/policy";
import InCall from "../components/InCall";
import Dialpad from "../components/Dialpad";
import DesktopPane from "../components/DesktopPane";
import FirstRunChecklist from "../components/FirstRunChecklist";
import FavoritesStrip, { FavoriteStar } from "../components/FavoritesStrip";
import { canCallNow, dialVoicemail, DIAG_CODE, lastDialled, pressCall, setDialGate, upstreamState, useDialer } from "../lib/dialer";
import { sanitizePostDial, splitPostDial } from "../phone/dtmf";
import { useMicCheck } from "../lib/mic";
import { canVideo } from "../lib/videoDevices";
import { cleanNumber, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { useT } from "../lib/i18n";

export { DIAG_CODE };

export default function PhonePage() {
  const call = usePhone((s) => s.call);
  if (call && call.state !== "incoming") return <InCall key={call.id} call={call} />;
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

/** #30: "Call with…": choose the line for this call only; the active line is not changed. */
function CallLineSheet({ lines, activeId, onClose, onPick }: { lines: { id: number; label: string; username: string; color?: string }[]; activeId: number | null; onClose: () => void; onPick: (id: number) => void }) {
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center" onClick={onClose}>
      <div role="dialog" aria-label="Choose line for this call" className="pb-safe w-full max-w-md rounded-t-2xl bg-surface p-4 md:rounded-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="font-semibold">Call with…</h2>
          <button aria-label="Close" className="p-2 text-muted" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <ul className="divide-y divide-border">
          {lines.map((p) => (
            <li key={p.id}>
              <button className="flex min-h-12 w-full items-center gap-3 py-2 text-left" aria-label={`Call with ${p.label}`} onClick={() => onPick(p.id)}>
                <span aria-hidden="true" className="h-3.5 w-3.5 shrink-0 rounded-full" style={{ backgroundColor: p.color }} />
                <span className="min-w-0 flex-1 truncate">
                  {p.label} · {p.username}
                </span>
                {p.id === activeId && <Check size={18} className="text-accent" />}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function Dialer() {
  const t = useT();
  const { profiles, activeProfileId, setPage, status } = useApp();
  const { reg, regError } = usePhone();
  const videoLine = usePhone((s) => activeProfileId !== null && !!s.videoByProfile[activeProfileId]) && canVideo();
  const { number, setNumber } = useDialer();
  const usable = profiles.filter((p) => p.is_enabled);
  const mic = useMicCheck(reg === "registered");
  const holdTimer = useRef<number | null>(null);
  const longPressed = useRef(false);
  const callTimer = useRef<number | null>(null);
  const callLong = useRef(false);
  const [lineSheet, setLineSheet] = useState(false);
  const suggestions = useDialSuggestions(number);
  const [active, setActive] = useState(-1);
  useEffect(() => setActive(-1), [number]);
  const emergency = useEmergencyConfirm(); // F2: confirm before dialing an emergency number
  const { ask, primer } = usePrimer(); // E3: explain the microphone prompt before the very first call
  const confirmEmergency = emergency.confirm;
  const askRef = useRef(ask);
  askRef.current = ask;
  const gate = useCallback(
    async (n: string) => {
      if (!(await confirmEmergency(n))) return false;
      if (wasPrimed("mic") || !navigator.mediaDevices?.getUserMedia) return true;
      const state = await navigator.permissions?.query({ name: "microphone" as PermissionName }).then((r) => r.state).catch(() => "unknown");
      if (state === "granted" || state === "denied") return true;
      return new Promise<boolean>((resolve) => askRef.current("mic", () => resolve(true)));
    },
    [confirmEmergency],
  );
  useEffect(() => {
    setDialGate(gate);
    return () => setDialGate(null);
  }, [gate]);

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
          <h2 className="text-lg font-semibold">{t("dialer.addAccountTitle")}</h2>
          <p className="mt-1 text-sm text-muted">{t("dialer.addAccountBody")}</p>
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
  // #30: long-press (or right-click) Call to pick the line for this one call
  const openLineSheet = () => {
    if (number && number !== DIAG_CODE && canCall && usable.length > 1) setLineSheet(true);
  };
  const callDown = () => {
    callLong.current = false;
    callTimer.current = window.setTimeout(() => {
      if (number && number !== DIAG_CODE && canCall && usable.length > 1) {
        callLong.current = true;
        setLineSheet(true);
      }
    }, 500);
  };
  const callUp = () => {
    if (callTimer.current) clearTimeout(callTimer.current);
    callTimer.current = null;
  };
  const delUp = () => {
    if (holdTimer.current) clearTimeout(holdTimer.current);
    holdTimer.current = null;
  };

  return (
    <div className="mx-auto flex h-full max-w-sm flex-col px-4 pt-3 pb-4">
      {primer}
      {lineSheet && <CallLineSheet lines={usable} activeId={activeProfileId} onClose={() => setLineSheet(false)} onPick={(id) => { setLineSheet(false); pressCall(id); }} />}
      <EmergencyConfirm number={emergency.pending} onConfirm={() => emergency.settle(true)} onCancel={() => emergency.settle(false)} />
      <div className="mb-2 flex items-center gap-2">
      {usable.length > 1 && (
        <LineChip />
      )}
        <VoicemailButton profileId={activeProfileId} className="ms-auto shrink-0" />
      </div>

      {regError && <p className="mb-2 rounded-xl bg-danger/10 px-3 py-2 text-center text-sm text-danger">{regError}</p>}

      {(mic.status === "blocked" || mic.status === "insecure") && (
        <Banner tone="warn">
          <span>
            {mic.status === "insecure"
              ? t("dialer.needsHttps")
              : t("dialer.micBlocked")}
          </span>
          {mic.status === "blocked" && (
            <button className="font-semibold underline" onClick={() => void mic.allow()}>
              {t("common.allow")}
            </button>
          )}
          {mic.error && <span className="basis-full text-xs">{mic.error}</span>}
        </Banner>
      )}

      {reg === "registered" && upstream === "rejected" && (
        <Banner>
          <span>{t("dialer.pbxRefused")}</span>
          <button className="font-semibold underline" onClick={() => setPage("profiles")}>
            {t("dialer.editAccount")}
          </button>
        </Banner>
      )}
      {reg === "registered" && upstream === "down" && <Banner tone="warn">{t("dialer.pbxDown")}</Banner>}

      <FirstRunChecklist />
      <FavoritesStrip />

      <div className="flex min-h-[10.5rem] flex-1 flex-col justify-center">
        <div className="relative flex min-h-[4.5rem] items-center justify-center">
          <input
            aria-label={t("dialer.number")}
            role="combobox"
            aria-expanded={suggestions.length > 0}
            aria-controls={SUGGESTION_LIST_ID}
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 && suggestions[active] ? optionId(active) : undefined}
            type="tel"
            dir="ltr"
            inputMode="tel"
            placeholder={t("dialer.enterNumber")}
            value={number}
            onChange={(e) => setNumber(e.target.value)}
            onPaste={(e) => {
              // keep "," (pause) and ";" (wait) so "602,4242#" can be pasted whole
              const sp = splitPostDial(e.clipboardData.getData("text"));
              const n = cleanNumber(sp.number) + sanitizePostDial(sp.postDial);
              if (!cleanNumber(sp.number)) return;
              e.preventDefault();
              setNumber(n);
            }}
            onKeyDown={(e) => {
              if ((e.key === "ArrowDown" || e.key === "ArrowUp") && suggestions.length) {
                e.preventDefault();
                const d = e.key === "ArrowDown" ? 1 : -1;
                setActive((a) => (a + d < 0 ? suggestions.length - 1 : a + d >= suggestions.length ? 0 : a + d));
              } else if (e.key === "Escape") setActive(-1);
              else if (e.key === "Enter") {
                const s = suggestions[active];
                if (s) pickSuggestion(s);
                else if (canCall) pressCall();
              }
            }}
            className="w-full bg-transparent px-10 text-center text-[clamp(1.6rem,8vw,2.4rem)] font-light tracking-wide outline-none placeholder:text-muted/60 placeholder:text-xl"
          />
          {number && number !== DIAG_CODE && <FavoriteStar number={number} className="absolute end-0" />}
        </div>
        <DialerHint number={number} />
        <div className="mt-1 h-[6.75rem] overflow-y-auto">
          {number ? <DialSuggestions items={suggestions} active={active} onActive={setActive} /> : <CallBackChip />}
        </div>
      </div>

      <Dialpad
        onKey={(k) => setNumber((n) => n + k)}
        longPress={{
          "1": () => void dialVoicemail(), // #27
          "*": () => setNumber((n) => n + ","), // #25: pause
          "#": () => setNumber((n) => n + ";"), // #25: wait
        }}
      />

      <div className="mx-auto mt-5 grid w-full max-w-[19rem] grid-cols-3 items-center gap-x-6">
        {videoLine ? (
          <button
            aria-label={t("dialer.videoCall")}
            title={t("dialer.videoCall")}
            disabled={!canCall || !number || number === DIAG_CODE}
            onClick={() => {
              void gate(number).then((ok) => {
                if (!ok) return;
                setNumber("");
                void phone.dial(number, undefined, { video: true });
              });
            }}
            className="mx-auto flex aspect-square w-14 items-center justify-center rounded-full bg-ok/15 text-ok transition active:scale-95 disabled:opacity-40"
          >
            <Video size={24} />
          </button>
        ) : (
          <span />
        )}
        <button
          aria-label={t("dialer.call")}
          title={!number && lastNumber ? t("dialer.redial", { number: lastNumber }) : undefined}
          disabled={!canCall}
          onPointerDown={callDown}
          onPointerUp={callUp}
          onPointerCancel={callUp}
          onPointerLeave={callUp}
          onContextMenu={(e) => {
            e.preventDefault();
            openLineSheet();
          }}
          onClick={() => {
            if (callLong.current) callLong.current = false;
            else pressCall();
          }}
          className="mx-auto flex aspect-square w-full max-w-[4.75rem] items-center justify-center rounded-full bg-ok text-white shadow-lg transition active:scale-95 disabled:opacity-40"
        >
          <Phone size={30} fill="currentColor" />
        </button>
        {number && (
          <button
            aria-label={t("dialer.delete")}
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
