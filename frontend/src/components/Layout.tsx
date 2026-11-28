import { Clock, Grid3x3, Menu, Settings2 } from "lucide-react";
import type { ReactNode } from "react";
import { usePhone } from "../phone/engine";
import { type Page, useApp } from "../store";
import Logo from "./Logo";
import RegBadge from "./RegBadge";

const TABS: { page: Page; label: string; icon: typeof Grid3x3 }[] = [
  { page: "phone", label: "Phone", icon: Grid3x3 },
  { page: "recents", label: "Recents", icon: Clock },
  { page: "profiles", label: "Accounts", icon: Settings2 },
  { page: "more", label: "More", icon: Menu },
];

export default function Layout({ children }: { children: ReactNode }) {
  const { page, setPage, profiles, activeProfileId } = useApp();
  const active = profiles.find((p) => p.id === activeProfileId);
  const inCall = usePhone((s) => !!s.call && s.call.state !== "ended");
  const current = page === "users" || page === "status" ? "more" : page === "diag" ? "phone" : page;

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
                {t.label}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex min-w-0 items-center gap-2">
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

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto h-full max-w-5xl">{children}</div>
      </main>

      <nav className="pb-safe border-t border-border bg-surface md:hidden">
        <div className="grid grid-cols-4">
          {TABS.map(({ page: p, label, icon: Icon }) => (
            <button
              key={p}
              onClick={() => setPage(p)}
              className={`flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${current === p ? "text-accent" : "text-muted"}`}
            >
              <Icon size={22} />
              {label}
            </button>
          ))}
        </div>
      </nav>
    </div>
  );
}
