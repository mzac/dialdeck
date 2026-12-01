import { Delete, Grid3x3, Phone, Star } from "lucide-react";
import { useState } from "react";
import Dialpad from "../components/Dialpad";
import FavoriteTiles from "../components/FavoriteTiles";
import ModeCall from "../components/ModeCall";
import { canCallNow, pressCall, useDialer } from "../lib/dialer";
import { useT } from "../lib/i18n";
import { cleanNumber, usePhone } from "../phone/engine";
import { useApp } from "../store";

/**
 * Simple home (#177, also the guest's home): giant favorite tiles and a big keypad. Sizes are in rem so the user's large
 * text setting scales them. No Accounts, no More; Settings is behind a long-press and the PIN (Layout).
 */
export default function SimpleHome() {
  const t = useT();
  const call = usePhone((s) => s.call);
  const reg = usePhone((s) => s.reg);
  const favorites = useApp((s) => s.favorites);
  const number = useDialer((s) => s.number);
  const setNumber = useDialer((s) => s.setNumber);
  const [keypad, setKeypad] = useState(false);
  const showKeypad = keypad || favorites.length === 0;

  if (call && call.state !== "incoming" && call.state !== "ended") {
    return (
      <div className="mx-auto flex h-full max-w-md items-center p-4">
        <ModeCall big />
      </div>
    );
  }

  const tab = (on: boolean) => `flex min-h-12 items-center justify-center gap-2 rounded-xl text-lg font-medium ${on ? "bg-accent text-accent-fg" : "bg-surface-2"}`;
  return (
    <div className="mx-auto flex h-full max-w-md flex-col gap-4 p-4">
      {reg !== "registered" && (
        <p role="status" className="rounded-xl bg-warn/15 px-3 py-2 text-center text-sm text-warn">
          {t("modes.notConnected")}
        </p>
      )}
      {favorites.length > 0 && (
        <div role="tablist" className="grid grid-cols-2 gap-2">
          <button type="button" role="tab" aria-selected={!showKeypad} className={tab(!showKeypad)} onClick={() => setKeypad(false)}>
            <Star size={20} /> {t("modes.favorites")}
          </button>
          <button type="button" role="tab" aria-selected={showKeypad} className={tab(showKeypad)} onClick={() => setKeypad(true)}>
            <Grid3x3 size={20} /> {t("modes.keypad")}
          </button>
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {showKeypad ? (
          <div className="flex flex-col items-center gap-3">
            <div className="flex min-h-14 w-full items-center gap-2">
              <output aria-label={t("modes.numberLabel")} dir="ltr" className="min-w-0 flex-1 truncate text-center text-4xl font-light tabular-nums">
                {number}
              </output>
              {number && (
                <button type="button" aria-label={t("modes.backspace")} className="p-3 text-muted" onClick={() => setNumber((n) => n.slice(0, -1))}>
                  <Delete size={28} />
                </button>
              )}
            </div>
            <Dialpad onKey={(k) => setNumber((n) => cleanNumber(n + k))} />
            <button
              type="button"
              aria-label={t("modes.call")}
              disabled={reg !== "registered" || !canCallNow(number)}
              onClick={() => pressCall()}
              className="flex min-h-16 w-full items-center justify-center gap-3 rounded-full bg-ok text-xl font-semibold text-white disabled:opacity-50"
            >
              <Phone size={26} fill="currentColor" /> {t("modes.call")}
            </button>
          </div>
        ) : (
          <FavoriteTiles />
        )}
      </div>
    </div>
  );
}
