import { Settings } from "lucide-react";
import { useRef, useState } from "react";
import { formatLocale, useT } from "../lib/i18n";
import { useModeStore } from "../lib/modes";
import { useApp } from "../store";
import ModeGate from "./ModeGate";

/** Guest: when the access ends (the server also stops it at that moment, see backend/modes.py). */
export function GuestBanner() {
  const t = useT();
  const at = useModeStore((s) => s.server?.expires_at);
  if (!at) return null;
  const when = new Intl.DateTimeFormat(formatLocale(), { dateStyle: "medium", timeStyle: "short" }).format(new Date(at));
  return (
    <div role="status" className="bg-warn/15 px-4 py-2 text-center text-sm text-warn">
      {t("modes.guest.banner", { when })}
    </div>
  );
}

const HOLD_MS = 700;

/**
 * Simple mode: Settings sits behind a long-press on the gear and then the PIN (or account password). A plain tap only
 * shows a hint; Enter on the focused gear (keyboard users cannot long-press) asks for the PIN straight away.
 */
export function SimpleSettingsGate() {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [hint, setHint] = useState(false);
  const timer = useRef(0);
  const held = useRef(false);
  const setPage = useApp((s) => s.setPage);
  const stop = () => {
    clearTimeout(timer.current);
    timer.current = 0;
  };
  return (
    <>
      <button
        type="button"
        aria-label={t("modes.simple.gear")}
        title={t("modes.simple.gearHint")}
        className="flex h-11 w-11 select-none items-center justify-center rounded-full bg-surface-2 text-muted"
        onPointerDown={() => {
          held.current = false;
          stop();
          timer.current = window.setTimeout(() => {
            held.current = true;
            setOpen(true);
          }, HOLD_MS);
        }}
        onPointerUp={stop}
        onPointerLeave={stop}
        onPointerCancel={stop}
        onContextMenu={(e) => e.preventDefault()}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            setOpen(true);
          }
        }}
        onClick={(e) => {
          if (e.detail === 0) return; // a keyboard "click": onKeyDown handled it
          if (!held.current) {
            setHint(true);
            window.setTimeout(() => setHint(false), 2500);
          }
        }}
      >
        <Settings size={18} />
      </button>
      {hint && (
        <span role="status" className="fixed end-3 top-16 z-10 rounded-lg bg-surface-2 px-3 py-2 text-xs text-muted shadow">
          {t("modes.simple.gearHint")}
        </span>
      )}
      {open && (
        <ModeGate
          title={t("modes.simple.enter")}
          intro={t("modes.simple.enterIntro")}
          onClose={() => setOpen(false)}
          onVerified={() => {
            setOpen(false);
            useModeStore.setState({ settingsUnlocked: true });
            setPage("settings");
          }}
        />
      )}
    </>
  );
}
