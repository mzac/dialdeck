import { LineChip } from "../components/LineChip";
import Tips from "../components/Tips";
import VoicemailButton from "../components/VoicemailButton";
import AudioSheet from "../components/AudioSheet";
import { Check, ClipboardPaste, Delete, Headphones, Keyboard, Phone, Video, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import DialSuggestions, { CallBackChip, DialerHint, optionId, pickSuggestion, SUGGESTION_LIST_ID, useDialSuggestions } from "../components/DialSuggestions";
import { usePrimer, wasPrimed } from "../components/PermissionPrimer";
import EmergencyConfirm from "../components/EmergencyConfirm";
import { useEmergencyConfirm } from "../lib/policy";
import InCall from "../components/InCall";
import Dialpad from "../components/Dialpad";
import DesktopPane from "../components/DesktopPane";
import FirstRunChecklist from "../components/FirstRunChecklist";
import FavoritesStrip, { FavoriteStar } from "../components/FavoritesStrip";
import PageButtonsStrip from "../components/PageButtonsStrip";
import FeatureStrip from "../components/FeatureStrip";
import { usePageSession } from "../lib/paging";
import PrivacyToggle from "../components/PrivacyToggle";
import { canCallNow, dialVoicemail, DIAG_CODE, lastDialled, pressCall, setDialGate, upstreamState, useDialer } from "../lib/dialer";
import { sanitizePostDial, splitPostDial } from "../phone/dtmf";
import { useMicCheck } from "../lib/mic";
import { canVideo } from "../lib/videoDevices";
import { cleanNumber, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { getLanguage, useT } from "../lib/i18n";
import { cleanTyped, displayPosAfter, familyFor, formatNumber, looksLikeNumber, rawCountBefore, sanityWarnings, type Warning } from "../lib/phoneFormat";
import { SLOT_DIGITS, useSpeedDial } from "../lib/speedDial";
import { SpeedDialSheet } from "../components/settings/SpeedDialSection";
import { toast } from "../lib/toast";
import { getRegion } from "../phone/tones";
import { useMode, useModeStore } from "../lib/modes";
import KioskHome from "./KioskHome";
import SimpleHome from "./SimpleHome";

export { DIAG_CODE };

/** The Phone page, or the reduced home for the user's mode (M3): kiosk grid, or simple home (also the guest's). */
export default function PhonePage() {
  const mode = useMode();
  const loaded = useModeStore((s) => s.loaded);
  if (!loaded) return null; // the mode decides the whole page: wait for it instead of flashing the full phone
  if (mode === "kiosk") return <KioskHome />;
  if (mode === "simple" || mode === "guest") return <SimpleHome />;
  return <FullPhonePage />;
}

function FullPhonePage() {
  const call = usePhone((s) => s.call);
  // A page (walkie-talkie) call keeps the dialer on screen: the held button must not unmount, or its release would hang up.
  const paging = usePageSession((s) => s.s !== null);
  if (call && call.state !== "incoming" && !paging) return <InCall key={call.id} call={call} />;
  // Desktop: dialer on the left, favorites + recent calls on the right. Phones just get the dialer.
  return (
    <div className="mx-auto h-full md:flex md:max-w-4xl md:gap-8 md:px-4 min-[900px]:max-w-7xl">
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
  const t = useT();
  return (
    <div role="presentation" className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center" onClick={(e) => e.target === e.currentTarget && onClose()} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={t("call.lineSheet.label")} className="pb-safe w-full max-w-md rounded-t-2xl bg-surface p-4 md:rounded-2xl">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="font-semibold">{t("call.lineSheet.title")}</h2>
          <button aria-label={t("common.close")} className="p-2 text-muted" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <ul className="divide-y divide-border">
          {lines.map((p) => (
            <li key={p.id}>
              <button className="flex min-h-12 w-full items-center gap-3 py-2 text-start" aria-label={t("call.lineSheet.pick", { label: p.label })} onClick={() => onPick(p.id)}>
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

const WARN_TEXT = { doubledCc: "dialer.warn.doubledCc", tooShort: "dialer.warn.tooShort", doubleZero: "dialer.warn.doubleZero" } as const;

/** #35: a likely typo in the number. "Fix" applies the obvious correction (or goes back to editing). */
function SanitySheet({ warnings, onCallAnyway, onFix, onClose }: { warnings: Warning[]; onCallAnyway: () => void; onFix: () => void; onClose: () => void }) {
  const t = useT();
  const fixRef = useRef<HTMLButtonElement>(null);
  useEffect(() => fixRef.current?.focus(), []);
  return (
    <div role="presentation" className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center" onClick={(e) => e.target === e.currentTarget && onClose()} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <div role="alertdialog" aria-label={t("dialer.warn.aria")} className="pb-safe w-full max-w-md space-y-3 rounded-t-2xl bg-surface p-4 md:rounded-2xl">
        <h2 className="font-semibold">{t("dialer.warn.title")}</h2>
        <ul className="space-y-1 text-sm">
          {warnings.map((w) => (
            <li key={w.code}>{t(WARN_TEXT[w.code])}</li>
          ))}
        </ul>
        <div className="flex flex-wrap justify-end gap-2">
          <button className="btn-ghost" onClick={onCallAnyway}>
            {t("dialer.warn.callAnyway")}
          </button>
          <button ref={fixRef} className="btn-primary" onClick={onFix}>
            {t("dialer.warn.fix")}
          </button>
        </div>
      </div>
    </div>
  );
}

/** #32: reads the clipboard only when tapped (never polls); offers it only if it looks like a number. */
function PasteChip({ onPaste }: { onPaste: (raw: string) => void }) {
  const t = useT();
  if (typeof navigator === "undefined" || !navigator.clipboard?.readText) return null;
  return (
    <button
      type="button"
      aria-label={t("dialer.pasteNumber")}
      className="mx-auto mb-1 flex items-center gap-1.5 rounded-full bg-surface-2 px-3 py-1.5 text-sm text-muted active:bg-surface-3"
      onClick={() => {
        navigator.clipboard
          .readText()
          .then((txt) => (looksLikeNumber(txt) ? onPaste(txt) : toast(t("dialer.pasteNone"), { tone: "info" })))
          .catch(() => toast(t("dialer.pasteDenied"), { tone: "info" }));
      }}
    >
      <ClipboardPaste size={14} aria-hidden="true" />
      {t("dialer.paste")}
    </button>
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
  // #22/#24: the field shows a formatted number but edits the raw one. `sel` is the selection in RAW characters.
  const inputRef = useRef<HTMLInputElement>(null);
  const sel = useRef<{ a: number; b: number } | null>(null); // null = caret at the end
  const pendingCaret = useRef<number | null>(null);
  const lastOwn = useRef<string | null>(null);
  const [textMode, setTextMode] = useState(false); // #33: abc keyboard for user@domain
  const [sanity, setSanity] = useState<{ warnings: Warning[]; go: () => void } | null>(null);
  const [assign, setAssign] = useState<number | null>(null);
  const [audio, setAudio] = useState(false); // #75: Audio sheet (microphone, speaker, ringer)
  useEffect(() => {
    void useSpeedDial.getState().load(true).catch(() => {});
  }, []);
  const family = familyFor(getRegion(), getLanguage());
  const display = textMode ? number : formatNumber(number, family);
  useEffect(() => {
    if (number !== lastOwn.current) sel.current = null; // changed from outside (suggestion, redial, clear): caret to the end
  }, [number]);
  useLayoutEffect(() => {
    const el = inputRef.current;
    const c = pendingCaret.current;
    pendingCaret.current = null;
    if (!el || c === null) return;
    const pos = textMode ? c : displayPosAfter(display, c);
    try {
      el.setSelectionRange(pos, pos);
    } catch {
      /* not a text-like input right now */
    }
  }, [display, textMode]);
  const edit = (raw: string, caret: number) => {
    lastOwn.current = raw;
    sel.current = { a: caret, b: caret };
    pendingCaret.current = caret;
    setNumber(raw);
  };
  const range = (raw: string) => {
    const s = sel.current ?? { a: raw.length, b: raw.length };
    return { a: Math.min(s.a, raw.length), b: Math.min(s.b, raw.length) };
  };
  const insertAt = (k: string) => {
    const raw = useDialer.getState().number;
    const { a, b } = range(raw);
    edit(raw.slice(0, a) + k + raw.slice(b), a + k.length);
  };
  const backspace = () => {
    const raw = useDialer.getState().number;
    const { a, b } = range(raw);
    if (a !== b) edit(raw.slice(0, a) + raw.slice(b), a);
    else if (a > 0) edit(raw.slice(0, a - 1) + raw.slice(a), a - 1);
  };
  const confirmSanity = (go: () => void) => {
    const n = useDialer.getState().number;
    const w = n && n !== DIAG_CODE ? sanityWarnings(n, family) : [];
    if (w.length) setSanity({ warnings: w, go });
    else go();
  };
  const tryCall = (profileId?: number) => confirmSanity(() => pressCall(profileId));
  const speedPress = (digit: number) => {
    const slot = useSpeedDial.getState().slots[digit];
    if (!slot) return setAssign(digit);
    void gateRef.current(slot.number).then((ok) => { if (ok) void phone.dialConfirm(slot.number); });
  };
  const emergency = useEmergencyConfirm(); // F2: confirm before dialing an emergency number
  const { ask, primer } = usePrimer(); // E3: explain the microphone prompt before the very first call
  const confirmEmergency = emergency.confirm;
  const askRef = useRef(ask);
  askRef.current = ask;
  const gateRef = useRef<(n: string) => Promise<boolean>>(async () => true);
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
    gateRef.current = gate;
  }, [gate]);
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
          {t("call.addAccount")}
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
      {lineSheet && <CallLineSheet lines={usable} activeId={activeProfileId} onClose={() => setLineSheet(false)} onPick={(id) => { setLineSheet(false); tryCall(id); }} />}
      {sanity && (
        <SanitySheet
          warnings={sanity.warnings}
          onClose={() => setSanity(null)}
          onCallAnyway={() => {
            const go = sanity.go;
            setSanity(null);
            go();
          }}
          onFix={() => {
            const fixed = sanity.warnings.find((w) => w.fixed)?.fixed;
            setSanity(null);
            if (fixed) edit(fixed, fixed.length);
            inputRef.current?.focus();
          }}
        />
      )}
      {assign !== null && <SpeedDialSheet digit={assign} initialNumber={number} onClose={() => setAssign(null)} />}
      <EmergencyConfirm number={emergency.pending} onConfirm={() => emergency.settle(true)} onCancel={() => emergency.settle(false)} />
      <div className="mb-2 flex items-center gap-2">
      {usable.length > 1 && (
        <LineChip />
      )}
        {activeProfileId !== null && <PrivacyToggle profileId={activeProfileId} />}
        <button type="button" className="btn-ghost ms-auto min-h-10 shrink-0 px-3" aria-label={t("incall.audioTitle")} title={t("incall.audioTitle")} onClick={() => setAudio(true)}>
          <Headphones size={20} />
        </button>
        <VoicemailButton profileId={activeProfileId} className="shrink-0" />
      </div>
      {audio && <AudioSheet ringer onClose={() => setAudio(false)} />}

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
      <Tips />
      {/* The quick-action strips may not push the keypad and Call button off a phone screen: cap their height and let them
          scroll, and let the number area shrink when they are present. */}
      <div className="max-h-[28vh] shrink-0 overflow-y-auto overscroll-contain">
        <FavoritesStrip />
        <PageButtonsStrip />
        <FeatureStrip where="phone" />
      </div>

      <div className="flex min-h-[7rem] flex-1 flex-col justify-center">
        <div className="relative flex min-h-[4.5rem] items-center justify-center">
          <button
            type="button"
            aria-label={t(textMode ? "dialer.numberKeyboard" : "dialer.textKeyboard")}
            aria-pressed={textMode}
            title={t("dialer.textKeyboardHelp")}
            className={`absolute start-0 p-2 ${textMode ? "text-accent" : "text-muted"}`}
            onClick={() => {
              setTextMode((m) => !m);
              inputRef.current?.focus();
            }}
          >
            <Keyboard size={20} />
          </button>
          <input
            ref={inputRef}
            data-dialer
            aria-label={t("dialer.number")}
            role="combobox"
            aria-expanded={suggestions.length > 0}
            aria-controls={SUGGESTION_LIST_ID}
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 && suggestions[active] ? optionId(active) : undefined}
            type={textMode ? "text" : "tel"}
            dir="ltr"
            inputMode={textMode ? "text" : "tel"}
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            placeholder={t("dialer.enterNumber")}
            value={display}
            onChange={(e) => {
              const v = e.target.value;
              const pos = e.target.selectionStart ?? v.length;
              edit(cleanTyped(v, textMode), cleanTyped(v.slice(0, pos), textMode).length);
            }}
            onSelect={(e) => {
              const el = e.currentTarget;
              const at = (i: number | null) => (textMode ? (i ?? 0) : rawCountBefore(el.value, i ?? 0));
              sel.current = { a: at(el.selectionStart), b: at(el.selectionEnd) };
            }}
            onPaste={(e) => {
              // keep "," (pause) and ";" (wait) so "602,4242#" can be pasted whole
              const sp = splitPostDial(e.clipboardData.getData("text"));
              const n = cleanNumber(sp.number) + sanitizePostDial(sp.postDial);
              if (!cleanNumber(sp.number)) return;
              e.preventDefault();
              edit(n, n.length);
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
                else if (canCall) tryCall();
              }
            }}
            className="w-full bg-transparent px-10 text-center text-[clamp(1.6rem,8vw,2.4rem)] font-light tracking-wide outline-none placeholder:text-muted/60 placeholder:text-xl"
          />
          {number && number !== DIAG_CODE && <FavoriteStar number={number} className="absolute end-0" />}
        </div>
        <DialerHint number={number} />
        <div className="mt-1 h-[6.75rem] overflow-y-auto">
          {number ? (
            <DialSuggestions items={suggestions} active={active} onActive={setActive} />
          ) : (
            <>
              <PasteChip onPaste={(txt) => { const sp = splitPostDial(txt.trim()); const n = cleanNumber(sp.number) + sanitizePostDial(sp.postDial); edit(n, n.length); }} />
              <CallBackChip />
            </>
          )}
        </div>
      </div>

      <Dialpad
        onKey={insertAt}
        longPress={{
          "1": () => void dialVoicemail(), // #27
          "*": () => insertAt(","), // #25: pause
          "#": () => insertAt(";"), // #25: wait
          // #28: on an empty dialer, hold 2-9 to call the saved number (or assign one)
          ...(number ? {} : Object.fromEntries(SLOT_DIGITS.map((d) => [String(d), () => speedPress(d)]))),
        }}
      />

      <div className="mx-auto mt-5 grid w-full max-w-[19rem] grid-cols-3 items-center gap-x-6">
        {videoLine ? (
          <button
            aria-label={t("dialer.videoCall")}
            title={t("dialer.videoCall")}
            disabled={!canCall || !number || number === DIAG_CODE}
            onClick={() => {
              confirmSanity(() => {
                void gate(number).then((ok) => {
                  if (!ok) return;
                  setNumber("");
                  void phone.dial(number, undefined, { video: true });
                });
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
            else tryCall();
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
              else backspace();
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
