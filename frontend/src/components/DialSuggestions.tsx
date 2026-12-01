import { ArrowUpLeft, PhoneOutgoing, UserPlus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { displayName } from "../lib/contacts";
import { openAddContact, useContacts } from "../lib/contactsStore";
import { canCallNow, DIAG_CODE, useDialer } from "../lib/dialer";
import { ago, callbackCandidate, type HistoryCall, suggest, type Suggestion } from "../lib/search";
import { useT } from "../lib/i18n";
import { phone, usePhone } from "../phone/engine";
import { stripPostDial } from "../phone/dtmf";
import { useApp } from "../store";
import Avatar from "./Avatar";
import Ltr from "./Ltr";

export const SUGGESTION_LIST_ID = "dial-suggestions";

/** Suggestions for the digits in the dialer (T9 names + number substrings). Memoised on the number and the data sets. */
export function useDialSuggestions(number: string): Suggestion[] {
  const contacts = useContacts((s) => s.contacts);
  const favorites = useApp((s) => s.favorites);
  const recents = usePhone((s) => s.recents);
  return useMemo(() => (number === DIAG_CODE ? [] : suggest(number, contacts, favorites, recents)), [number, contacts, favorites, recents]);
}

/** Tap a suggestion to call it (or just fill it when calling isn't possible right now). */
export function pickSuggestion(s: Suggestion) {
  const { setNumber } = useDialer.getState();
  if (canCallNow(s.number)) {
    setNumber("");
    void phone.dial(s.number);
  } else setNumber(s.number);
}

export const optionId = (i: number) => `${SUGGESTION_LIST_ID}-${i}`;

/**
 * Listbox of up to 4 suggestions. The number input should be `role="combobox"` with `aria-controls={SUGGESTION_LIST_ID}`
 * and `aria-activedescendant={optionId(active)}`; ArrowUp/Down/Enter are handled by the Dialer's onKeyDown using `active`.
 */
export default function DialSuggestions({ items, active, onActive }: { items: Suggestion[]; active: number; onActive: (i: number) => void }) {
  const t = useT();
  useEffect(() => {
    if (active >= 0) document.getElementById(optionId(active))?.scrollIntoView({ block: "nearest" });
  }, [active]);
  if (items.length === 0) return null;
  return (
    <div id={SUGGESTION_LIST_ID} role="listbox" aria-label={t("call.suggest.list")} className="w-full space-y-1 overflow-y-auto">
      {items.map((s, i) => (
        <div key={s.key} role="presentation" className="flex items-center gap-1">
          <button
            type="button"
            id={optionId(i)}
            role="option"
            aria-selected={i === active}
            aria-label={t("call.suggest.option", { name: s.name || t("incoming.unknown"), number: s.number })}
            tabIndex={-1}
            onMouseEnter={() => onActive(i)}
            onClick={() => pickSuggestion(s)}
            className={`flex min-h-10 min-w-0 flex-1 items-center gap-2 rounded-xl px-2 py-1 text-start active:bg-surface-3 ${i === active ? "bg-surface-3" : "bg-surface-2"}`}
          >
            <Avatar name={s.name || s.number} size={28} />
            <span className="min-w-0 flex-1 truncate text-sm font-medium">{s.name || s.number}</span>
            {s.name && <Ltr className="shrink-0 text-sm text-muted">{s.number}</Ltr>}
          </button>
          <button
            type="button"
            aria-label={t("call.suggest.fill", { name: s.name || t("incoming.unknown"), number: s.number })}
            title={t("call.suggest.fillTitle")}
            onClick={() => useDialer.getState().setNumber(s.number)}
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-muted active:text-text"
          >
            <ArrowUpLeft size={18} className="rtl:-scale-x-100" />
          </button>
        </div>
      ))}
    </div>
  );
}

/** One line under the number: the recognised contact name, or an "Add to contacts" link for unknown numbers of 3+ digits. */
export function DialerHint({ number }: { number: string }) {
  const t = useT();
  useContacts((s) => s.contacts); // re-render when the address book changes
  useApp((s) => s.favorites);
  const digits = number.replace(/\D/g, "");
  const name = number && number !== DIAG_CODE ? displayName(number) : "";
  return (
    <div className="flex h-6 items-center justify-center text-sm" aria-live="polite">
      {name ? (
        <span aria-label={t("call.suggest.contact", { name })} className="truncate font-medium text-accent">
          {name}
        </span>
      ) : digits.length >= 3 && number !== DIAG_CODE ? (
        <button type="button" aria-label={t("call.suggest.save")} onClick={() => openAddContact({ number })} className="flex items-center gap-1 text-muted underline-offset-2 hover:underline">
          <UserPlus size={14} /> {t("call.suggest.save")}
        </button>
      ) : null}
    </div>
  );
}

/** Empty dialer: "Call back Bob · missed 5 min ago" for the newest unseen missed call under 24 h. */
export function CallBackChip() {
  const t = useT();
  const [calls, setCalls] = useState<HistoryCall[]>([]);
  const [now, setNow] = useState(Date.now());
  const seenAt = useApp((s) => s.recentsSeenAt);
  const reg = usePhone((s) => s.reg);
  const lastAt = usePhone((s) => s.recents[0]?.at ?? 0);
  useContacts((s) => s.contacts);

  useEffect(() => {
    let alive = true;
    const load = () =>
      document.visibilityState === "visible" &&
      api
        .get<HistoryCall[]>("/api/history?limit=30")
        .then((c) => alive && setCalls(c))
        .catch(() => {});
    void load();
    const t1 = window.setInterval(load, 15000);
    const t2 = window.setInterval(() => setNow(Date.now()), 30000);
    document.addEventListener("visibilitychange", load);
    return () => {
      alive = false;
      clearInterval(t1);
      clearInterval(t2);
      document.removeEventListener("visibilitychange", load);
    };
  }, []);

  // A call just ended locally: the server row lands a moment later.
  useEffect(() => {
    if (!lastAt) return;
    const t = window.setTimeout(() => {
      api
        .get<HistoryCall[]>("/api/history?limit=30")
        .then(setCalls)
        .catch(() => {});
      setNow(Date.now());
    }, 1500);
    return () => clearTimeout(t);
  }, [lastAt]);

  const m = callbackCandidate(calls, seenAt, now);
  if (!m) return null;
  const name = displayName(m.remote_number, m.remote_name) || m.remote_number;
  return (
    <button
      type="button"
      aria-label={t("call.suggest.callBack", { name })}
      disabled={reg !== "registered"}
      onClick={() => void phone.dial(stripPostDial(m.remote_number))}
      className="mx-auto flex max-w-full items-center gap-2 rounded-full bg-danger/10 px-4 py-2 text-sm font-medium text-danger active:scale-95 disabled:opacity-50"
    >
      <PhoneOutgoing size={16} className="shrink-0" />
      <span className="truncate">
        {t("call.suggest.callBackMissed", { name, ago: ago(m.started_at, now) })}
      </span>
    </button>
  );
}
