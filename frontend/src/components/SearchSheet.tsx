import { Phone, Search, UserPlus, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { create } from "zustand";
import { api } from "../api";
import { displayName } from "../lib/contacts";
import { openAddContact, useContacts } from "../lib/contactsStore";
import { useDialer } from "../lib/dialer";
import { useT } from "../lib/i18n";
import { useLdapSearch } from "../lib/ldapApi";
import { type HistoryCall, searchAll, type SearchHit, type VoicemailBox } from "../lib/search";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import Avatar from "./Avatar";
import Ltr from "./Ltr";

const useSearchUI = create<{ open: boolean }>(() => ({ open: false }));

export const openSearch = () => useSearchUI.setState({ open: true });
export const closeSearch = () => useSearchUI.setState({ open: false });

/** Header button for the Phone page (or any header): opens the global search. */
export function SearchButton({ className = "" }: { className?: string }) {
  const t = useT();
  return (
    <button type="button" aria-label={t("call.search.button")} title={t("call.search.shortcut")} onClick={openSearch} className={`btn-ghost min-h-10 px-3 ${className}`}>
      <Search size={20} />
    </button>
  );
}

const typing = (t: EventTarget | null) => {
  const el = t as HTMLElement | null;
  return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
};

/**
 * Mount once (Phone.tsx does; an app-level host works too): owns the "/" shortcut (desktop, not while typing in a field)
 * and renders the sheet. Mounting it twice would open two sheets, so keep a single instance.
 */
export function SearchSheetHost() {
  const open = useSearchUI((s) => s.open);
  const inCall = usePhone((s) => !!s.call);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || typing(e.target) || document.querySelector('[aria-modal="true"]')) return;
      e.preventDefault();
      openSearch();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  if (!open || inCall) return null;
  return <SearchSheet />;
}

type Row = Omit<SearchHit, "group"> & { group: SearchHit["group"] | "Directory" };
const GROUPS: Row["group"][] = ["Contacts", "Favorites", "Recent calls", "Voicemail", "Directory"];
const GROUP_KEY = {
  Contacts: "call.search.group.Contacts",
  Favorites: "call.search.group.Favorites",
  "Recent calls": "call.search.group.RecentCalls",
  Voicemail: "call.search.group.Voicemail",
  Directory: "call.search.group.Directory",
} as const;

function SearchSheet() {
  const t = useT();
  const contacts = useContacts((s) => s.contacts);
  const favorites = useApp((s) => s.favorites);
  const setPage = useApp((s) => s.setPage);
  const reg = usePhone((s) => s.reg);
  const [q, setQ] = useState("");
  const [history, setHistory] = useState<HistoryCall[]>([]);
  const [voicemail, setVoicemail] = useState<VoicemailBox[]>([]);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const opener = useRef<Element | null>(document.activeElement);

  useEffect(() => {
    input.current?.focus();
    const prev = opener.current as HTMLElement | null;
    api.get<HistoryCall[]>("/api/history?limit=100").then(setHistory).catch(() => {});
    api.get<VoicemailBox[]>("/api/voicemail").then(setVoicemail).catch(() => {});
    return () => prev?.focus?.();
  }, []);

  const local = useMemo(() => searchAll(q, contacts, favorites, history, voicemail, displayName), [q, contacts, favorites, history, voicemail]);
  const people = useLdapSearch(q);
  const hits: Row[] = useMemo(() => {
    const have = new Set(local.map((h) => h.number.replace(/\D/g, "")));
    const dir: Row[] = people.flatMap((p) =>
      p.numbers
        .filter((n) => !have.has(n.replace(/\D/g, "")))
        .slice(0, 2)
        .map((n) => ({ key: `ldap:${p.name}:${n}`, group: "Directory" as const, name: p.name, number: n })),
    );
    return [...local, ...dir.slice(0, 8)];
  }, [local, people]);
  useEffect(() => setActive(0), [q]);

  const fill = (h: Row) => {
    useDialer.getState().setNumber(h.number);
    closeSearch();
    setPage("phone");
  };
  const call = (h: Row) => {
    closeSearch();
    setPage("phone");
    void phone.dial(h.number);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      closeSearch();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (hits.length) setActive((a) => (a + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % hits.length);
    } else if (e.key === "Enter" && hits[active]) {
      e.preventDefault();
      if (reg === "registered") call(hits[active]);
      else fill(hits[active]);
    }
  };

  let index = -1;
  return createPortal(
    <div role="presentation" className="fixed inset-0 z-40 flex items-start justify-center bg-black/50 md:pt-[10vh]" onClick={(e) => e.target === e.currentTarget && closeSearch()} onKeyDown={onKeyDown}>
      <div role="dialog" aria-modal="true" aria-label={t("call.search.dialog")} className="pt-safe flex h-full w-full max-w-md flex-col bg-bg md:h-auto md:max-h-[70vh] md:rounded-2xl md:shadow-xl">
        <div className="flex items-center gap-2 border-b border-border p-3">
          <Search size={18} className="shrink-0 text-muted" />
          <input
            ref={input}
            role="combobox"
            aria-label={t("call.search.input")}
            aria-expanded={hits.length > 0}
            aria-controls="global-search-results"
            aria-activedescendant={hits[active] ? `gs-${hits[active].key}` : undefined}
            className="min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-muted"
            placeholder={t("call.search.placeholder")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            autoComplete="off"
          />
          <button type="button" aria-label={t("call.search.close")} onClick={closeSearch} className="p-2 text-muted">
            <X size={20} />
          </button>
        </div>
        <div id="global-search-results" role="listbox" aria-label={t("call.search.results")} className="min-h-0 flex-1 overflow-y-auto p-2">
          {q.trim() && hits.length === 0 && <p className="p-6 text-center text-sm text-muted">{t("call.search.none")}</p>}
          {!q.trim() && <p className="p-6 text-center text-sm text-muted">{t("call.search.hint")}</p>}
          {GROUPS.map((g) => {
            const rows = hits.filter((h) => h.group === g);
            if (!rows.length) return null;
            return (
              <div key={g} role="group" aria-label={t(GROUP_KEY[g])} className="mb-2">
                <div className="px-2 py-1 text-xs font-semibold tracking-wide text-muted uppercase">{t(GROUP_KEY[g])}</div>
                {rows.map((h) => {
                  const i = ++index;
                  return (
                    <div key={h.key} role="presentation" className="flex items-center gap-1">
                      <button
                        type="button"
                        id={`gs-${h.key}`}
                        role="option"
                        aria-selected={i === active}
                        tabIndex={-1}
                        aria-label={t("call.search.result", { name: h.name, number: h.number })}
                        onClick={() => fill(h)}
                        className={`flex min-h-12 min-w-0 flex-1 items-center gap-3 rounded-xl px-2 text-start ${i === active ? "bg-surface-2" : ""}`}
                      >
                        <Avatar name={h.name} size={36} />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium">{h.name}</span>
                          <span className="block truncate text-sm text-muted">
                            <Ltr>{h.number}</Ltr>
                            {h.detail ? ` · ${h.detail}` : ""}
                          </span>
                        </span>
                      </button>
                      {g === "Directory" && (
                        <button type="button" aria-label={t("call.search.addAria", { name: h.name, number: h.number })} onClick={() => { closeSearch(); openAddContact({ name: h.name, number: h.number }); }} className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl text-muted">
                          <UserPlus size={20} />
                        </button>
                      )}
                      <button type="button" aria-label={t("call.search.callAria", { name: h.name, number: h.number })} disabled={reg !== "registered"} onClick={() => call(h)} className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl text-ok disabled:opacity-40">
                        <Phone size={20} />
                      </button>
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
    </div>,
    document.body,
  );
}
