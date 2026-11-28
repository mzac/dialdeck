import { BellOff, BellRing, BookUser, Clock, Grid3x3, Menu, Settings2, X } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { api } from "../api";
import { phone, usePhone } from "../phone/engine";
import { type Page, useApp } from "../store";
import Logo from "./Logo";
import RegBadge from "./RegBadge";

const TABS: { page: Page; label: string; icon: typeof Grid3x3 }[] = [
  { page: "phone", label: "Phone", icon: Grid3x3 },
  { page: "recents", label: "Recents", icon: Clock },
  { page: "contacts", label: "Contacts", icon: BookUser },
  { page: "profiles", label: "Accounts", icon: Settings2 },
  { page: "more", label: "More", icon: Menu },
];

export default function Layout({ children }: { children: ReactNode }) {
  const { page, setPage, profiles, activeProfileId } = useApp();
  const active = profiles.find((p) => p.id === activeProfileId);
  const inCall = usePhone((s) => !!s.call && s.call.state !== "ended");
  const dnd = usePhone((s) => s.dnd);
  const notice = usePhone((s) => s.notice);
  const recents = usePhone((s) => s.recents);
  const seenAt = useApp((s) => s.recentsSeenAt);
  const markSeen = useApp((s) => s.markRecentsSeen);
  const localMissed = recents.filter((r) => r.direction === "in" && !r.answered && !r.answeredElsewhere && !r.declined && r.at > seenAt).length;
  // Server history also counts calls missed while no device was online; fall back to local.
  const [serverMissed, setServerMissed] = useState<number | null>(null);
  useEffect(() => {
    let alive = true;
    const poll = () =>
      api
        .get<{ missed: number }>(`/api/history/unseen?since=${seenAt}`)
        .then((r) => alive && setServerMissed(r.missed))
        .catch(() => {});
    void poll();
    const t = window.setInterval(poll, 15000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [seenAt, recents.length]);
  const missed = serverMissed ?? localMissed;

  // Opening Recents (or a call missed while it's open) clears the badge.
  useEffect(() => {
    if (page === "recents" && missed > 0) markSeen();
  }, [page, missed, markSeen]);
  useEffect(() => {
    document.title = missed > 0 ? `(${missed}) DialDeck` : "DialDeck";
  }, [missed]);

  const current = page === "users" || page === "status" || page === "settings" ? "more" : page === "diag" ? "phone" : page;

  return (
    <div className="flex h-full flex-col">
      <header className="pt-safe border-b border-border bg-surface">
        <div className="mx-auto flex h-14 max-w-5xl items-center gap-3 px-4">
          <Logo />
          <nav className="ml-6 hidden gap-1 md:flex">
            {TABS.map((t) => (
              <button
                key={t.page}
                onClick={() => setPage(t.page)}
                className={`rounded-lg px-3 py-2 text-sm font-medium ${current === t.page ? "bg-surface-2 text-text" : "text-muted hover:text-text"}`}
              >
                <span className="relative">
                  {t.label}
                  {t.page === "recents" && missed > 0 && <Badge n={missed} />}
                </span>
              </button>
            ))}
          </nav>
          <div className="ml-auto flex min-w-0 items-center gap-2">
            <button
              type="button"
              aria-label="Do not disturb"
              aria-pressed={dnd}
              title={dnd ? "Do not disturb is on" : "Do not disturb"}
              onClick={() => phone.setDnd(!dnd)}
              className={`flex h-8 w-8 items-center justify-center rounded-full ${dnd ? "bg-warn/20 text-warn" : "bg-surface-2 text-muted"}`}
            >
              {dnd ? <BellOff size={16} /> : <BellRing size={16} />}
            </button>
            {active && <span className="hidden truncate text-sm text-muted sm:inline">{active.label}</span>}
            <RegBadge />
          </div>
        </div>
      </header>

      {inCall && page !== "phone" && (
        <button onClick={() => setPage("phone")} className="bg-ok py-2 text-center text-sm font-medium text-white">
          Call in progress · tap to return
        </button>
      )}

      {notice && (
        <div role="status" className="flex items-center gap-2 bg-warn/15 px-4 py-2 text-sm text-warn">
          <span className="flex-1">{notice}</span>
          <button aria-label="Dismiss" onClick={() => phone.dismissNotice()}>
            <X size={16} />
          </button>
        </div>
      )}

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto h-full max-w-5xl">{children}</div>
      </main>

      <nav className="pb-safe border-t border-border bg-surface md:hidden">
        <div className="grid grid-cols-5">
          {TABS.map(({ page: p, label, icon: Icon }) => (
            <button
              key={p}
              onClick={() => setPage(p)}
              className={`flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${current === p ? "text-accent" : "text-muted"}`}
            >
              <span className="relative">
                <Icon size={22} />
                {p === "recents" && missed > 0 && <Badge n={missed} />}
              </span>
              {label}
            </button>
          ))}
        </div>
      </nav>
    </div>
  );
}

function Badge({ n }: { n: number }) {
  return (
    <span
      aria-label={`${n} missed`}
      className="absolute -top-1.5 -right-3 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] leading-none font-semibold text-white"
    >
      {n > 9 ? "9+" : n}
    </span>
  );
}
