// Desktop keyboard support: type digits, Enter to call/answer, Esc to hang up/decline, M to mute, hold Space to talk while muted, paste a number.
import { useEffect } from "react";
import { create } from "zustand";
import { phone, usePhone, cleanNumber } from "../phone/engine";
import { keyBeep } from "../phone/tones";
import { useApp } from "../store";
import type { MessageKey } from "./i18n";
import { canCallNow, pressCall, useDialer } from "./dialer";
import { initAudioUx } from "./hotplug";
import { isAppLocked } from "./appLock";
import { canPtt, pttStart, pttStop, usePtt } from "./pushToTalk";

/** Whether the `?` shortcut list (components/ShortcutSheet.tsx) is open. */
export const useShortcutSheet = create<{ open: boolean }>(() => ({ open: false }));

const DIAL_KEYS =/^[0-9*#+]$/;

/** The shortcuts handled below, for Help (Settings > Help). Keep in step with `onKey` / `onPaste`. */
export const SHORTCUTS: { keys: string[]; label: MessageKey }[] = [
  { keys: ["0-9", "*", "#", "+"], label: "help.key.digits" },
  { keys: ["Backspace"], label: "help.key.backspace" },
  { keys: ["Enter"], label: "help.key.enter" },
  { keys: ["Esc"], label: "help.key.esc" },
  { keys: ["M"], label: "help.key.mute" },
  { keys: ["Space"], label: "help.key.space" },
  { keys: ["0-9", "*", "#"], label: "help.key.digitsCall" },
  { keys: ["Ctrl/Cmd", "V"], label: "help.key.paste" },
];

const typingElsewhere = (t: EventTarget | null) => {
  const el = t as HTMLElement | null;
  if (!el?.tagName) return false;
  if (el.isContentEditable) return true;
  if (!/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return false;
  return el.getAttribute("aria-label") !== "Number"; // the dialer field handles itself
};

export function useKeyboard(enabled: boolean) {
  useEffect(() => {
    if (!enabled) return;
    initAudioUx(); // hot-plug + OS mute sync listeners (lib/hotplug.ts)

    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
      const target = e.target as HTMLElement | null;
      if (typingElsewhere(target)) return;
      const inNumber = target?.getAttribute?.("aria-label") === "Number";
      const onButton = !!target && /^(BUTTON|A)$/.test(target.tagName);
      const { call } = usePhone.getState();
      const page = useApp.getState().page;

      // Incoming call: works on any page.
      if (call?.state === "incoming") {
        if (e.key === "Enter" && !onButton) {
          e.preventDefault();
          useApp.getState().setPage("phone");
          void phone.answer();
        } else if (e.key === "Escape") {
          e.preventDefault();
          phone.hangup();
        }
        return;
      }
      if (isAppLocked()) return; // the lock screen has its own controls; no shortcut may act on what is behind it
      if (useShortcutSheet.getState().open) {
        // the sheet is modal: Esc closes it (and nothing else), every other key is ignored
        if (e.key === "Escape") {
          e.preventDefault();
          useShortcutSheet.setState({ open: false });
        } else if (e.key === "?") {
          e.preventDefault();
          useShortcutSheet.setState({ open: false });
        }
        return;
      }
      if (e.key === "?" && !inNumber) {
        e.preventDefault();
        useShortcutSheet.setState((s) => ({ open: !s.open })); // #169: ShortcutSheet lists SHORTCUTS
        return;
      }
      if (page !== "phone") return;

      if (call) {
        if (call.state === "ended") {
          if (e.key === "Escape") phone.dismissCall();
          return;
        }
        if (e.key === " " && canPtt()) {
          e.preventDefault(); // push-to-talk: hold Space while muted (also stops Space "clicking" a focused button)
          if (!e.repeat) pttStart();
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          phone.hangup();
        } else if (e.key.toLowerCase() === "m" && call.state === "active") {
          phone.toggleMute();
        } else if (DIAL_KEYS.test(e.key) && call.state === "active") {
          e.preventDefault();
          keyBeep(e.key);
          phone.sendDtmf(e.key);
        }
        return;
      }

      // The number field already types, deletes and (via its own handler) calls.
      if (inNumber) return;
      const { number, setNumber } = useDialer.getState();
      if (DIAL_KEYS.test(e.key)) {
        e.preventDefault();
        keyBeep(e.key);
        setNumber((n) => n + e.key);
      } else if (e.key === "Backspace") {
        e.preventDefault();
        setNumber((n) => n.slice(0, -1));
      } else if (e.key === "Enter" && !onButton && canCallNow(number)) {
        e.preventDefault();
        pressCall();
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key !== " ") return;
      if (usePtt.getState().talking) e.preventDefault();
      pttStop();
    };
    const onBlur = () => pttStop();

    const onPaste = (e: ClipboardEvent) => {
      if (isAppLocked() || useApp.getState().page !== "phone" || usePhone.getState().call) return;
      if (typingElsewhere(e.target)) return;
      if ((e.target as HTMLElement | null)?.getAttribute?.("aria-label") === "Number") return; // handled on the field
      const text = e.clipboardData?.getData("text") ?? "";
      const n = cleanNumber(text);
      if (!n) return;
      e.preventDefault();
      useDialer.getState().setNumber(n);
    };

    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    window.addEventListener("paste", onPaste);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      pttStop();
      window.removeEventListener("paste", onPaste);
    };
  }, [enabled]);
}
