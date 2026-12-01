import { Lock } from "lucide-react";
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { unlock, useAppLock } from "../lib/appLock";
import { useT } from "../lib/i18n";
import { useShortcutSheet } from "../lib/keyboard";
import { useModeStore } from "../lib/modes";
import ModeCall from "./ModeCall";
import { closeSearch } from "./SearchSheet";
import SecretForm from "./SecretForm";

/**
 * The lock screen (#195). A privacy screen, not a security boundary (see AppLockSection).
 *
 * It must not leak: the overlay is opaque and rendered in a portal on <body>; every OTHER child of <body> (the app, the
 * sheets and the search sheet, which are portals too, the toaster) is made `inert` while it shows, so nothing behind it
 * can be reached with the keyboard, read by a screen reader or opened by a shortcut, and a MutationObserver inerts
 * anything that is added later. Escape, Back and hash changes only act on what is hidden behind it. The only live
 * parts are its own: the PIN form and, per the product decision, Answer / Decline for a ringing call and Mute / Hang up
 * for a call in progress (the caller of a ringing call is shown so you can decide).
 */
export default function AppLock() {
  const locked = useAppLock((s) => s.cfg.on && s.cfg.locked);
  if (!locked) return null;
  return <LockScreen />;
}

function LockScreen() {
  const t = useT();
  const host = useRef<HTMLDivElement>(null);
  const hasPin = useModeStore((s) => s.server?.applock_set ?? true);

  useEffect(() => {
    const touched = new Set<Element>();
    const apply = () => {
      for (const el of Array.from(document.body.children)) {
        if (el === host.current?.parentElement || el === host.current || el.contains(host.current)) continue;
        if (!(el as HTMLElement).inert) {
          (el as HTMLElement).inert = true;
          touched.add(el);
        }
      }
    };
    closeSearch(); // nothing the user was looking at stays open behind the lock
    useShortcutSheet.setState({ open: false });
    (document.activeElement as HTMLElement | null)?.blur?.();
    apply();
    const mo = new MutationObserver(apply);
    mo.observe(document.body, { childList: true });
    return () => {
      mo.disconnect();
      for (const el of touched) (el as HTMLElement).inert = false;
    };
  }, []);

  return createPortal(
    <div
      ref={host}
      role="dialog"
      aria-modal="true"
      aria-label={t("modes.lock.title")}
      data-testid="app-lock"
      className="pt-safe pb-safe fixed inset-0 z-[200] flex flex-col items-center justify-center overflow-y-auto bg-surface px-6 text-text"
    >
      <div className="flex w-full max-w-xs flex-col items-center gap-6 py-8">
        <ModeCall incoming />
        <div className="flex flex-col items-center gap-2 text-center">
          <span className="flex h-14 w-14 items-center justify-center rounded-full bg-surface-2 text-muted">
            <Lock size={26} />
          </span>
          <h1 className="text-xl font-semibold">{t("modes.lock.title")}</h1>
          <p className="text-sm text-muted">{t("modes.lock.intro")}</p>
        </div>
        <SecretForm hasPin={hasPin} onVerified={unlock} />
      </div>
    </div>,
    document.body,
  );
}
