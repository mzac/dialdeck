import { BellOff, BellRing, BookUser, Clock, Grid3x3, Settings, Mic, MicOff, PhoneOff, Settings2, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { phone, usePhone } from "../phone/engine";
import { type Page, useApp } from "../store";
import { setBadge } from "../lib/badge";
import { displayName } from "../lib/contacts";
import { applyTabState } from "../lib/tabState";
import { SignInBanner } from "../pages/Devices";
import { SearchButton } from "./SearchSheet";
import MiniCallWindow, { PopOutButton } from "./MiniCallWindow";
import Logo from "./Logo";
import AnnouncementBanner from "./AnnouncementBanner";
import NotesInbox from "./NotesInbox";
import DemoBanner from "./DemoBanner";
import RegBadge from "./RegBadge";
import AccountMenu from "./AccountMenu";
import { useTabs, visibleTabs } from "../lib/tabs";
import { MOTION_CSS, prefersReducedMotion } from "./Sheet";
import { syncLocaleFromServer, type MessageKey, useT } from "../lib/i18n";
import { useAppLock, useAppLockWatch } from "../lib/appLock";
import { allowedPages, useMode, useModeStore, useModeSync } from "../lib/modes";
import AppLock from "./AppLock";
import { GuestBanner, SimpleSettingsGate } from "./ModeChrome";

const TABS: { page: Page; label: MessageKey; icon: typeof Grid3x3 }[] = [
  { page: "phone", label: "nav.phone", icon: Grid3x3 },
  { page: "recents", label: "nav.recents", icon: Clock },
  { page: "contacts", label: "nav.contacts", icon: BookUser },
  { page: "profiles", label: "nav.accounts", icon: Settings2 },
  { page: "settings", label: "nav.settings", icon: Settings },
];

let firstTabApplied = false; // choose-the-first-tab (#156) applies once per page load

export default function Layout({ children }: { children: ReactNode }) {
  const t = useT();
  const tabPrefs = useTabs();
  useEffect(() => void syncLocaleFromServer(), []); // saved language and time format follow the user across devices
  const { page, prevPage, setPage: rawSetPage, profiles, activeProfileId, user } = useApp();
  // M3: simple mode / kiosk / guest reduce the chrome; the app lock covers everything (components/AppLock.tsx).
  const mode = useMode();
  const settingsUnlocked = useModeStore((s) => s.settingsUnlocked);
  const modeLoaded = useModeStore((s) => s.loaded);
  const locked = useAppLock((s) => s.cfg.on && s.cfg.locked);
  useModeSync(user?.id);
  useAppLockWatch(user?.id, () => !!usePhone.getState().call);
  const allowed = allowedPages(mode, settingsUnlocked);
  const reduced = mode === "kiosk" || mode === "guest";
  // #144: tab changes fade the page area in (below). Not the View Transitions API: its snapshot overlay swallows taps
  // made during the transition, so a quick second tap was lost.
  const setPage = (p: Page) => rawSetPage(p);
  const tabs = visibleTabs(tabPrefs, profiles.length > 0)
    .filter((p) => !allowed || allowed.includes(p))
    .map((p) => TABS.find((x) => x.page === p)!);
  useEffect(() => {
    if (!modeLoaded) return; // until /api/me/mode answers, don't bounce a normal user's deep link
    // kiosk, guest and simple mode only reach their own pages: a hash typed by hand or an old bookmark lands on Phone
    if (allowed && !allowed.includes(page) && !(page === "calldetail" && allowed.includes("recents"))) rawSetPage("phone");
  }, [mode, settingsUnlocked, page, modeLoaded]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    // #156: opening DialDeck at `/` (no page in the URL) goes to the user's chosen first tab. Phone is the default.
    if (firstTabApplied) return;
    firstTabApplied = true;
    const hash = location.hash.replace(/^#\/?/, "");
    if (hash === "" && tabPrefs.first !== "phone") {
      history.replaceState(null, "", `#${tabPrefs.first}`);
      useApp.setState({ page: tabPrefs.first });
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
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
  // E2: tab title + favicon (#138), app icon badge (#124: missed + waiting voicemail)
  const ringing = usePhone((s) => s.calls.find((c) => c.state === "incoming"));
  const live = usePhone((s) => s.call);
  // locked: the tab title names nobody and shows no missed count (it is visible in the tab strip and task switchers)
  const tabName = locked ? "" : ringing ? displayName(ringing.remote, ringing.remoteName) : live && live.state !== "ended" ? displayName(live.remote, live.remoteName) : "";
  useEffect(() => {
    if (ringing) applyTabState({ kind: "ringing", name: tabName });
    else if (live && live.state !== "ended") applyTabState({ kind: "incall", name: tabName });
    else if (missed > 0 && !locked) applyTabState({ kind: "missed", missed });
    else applyTabState({ kind: "idle" });
  }, [!!ringing, live?.id, live?.state, tabName, missed, locked]); // eslint-disable-line react-hooks/exhaustive-deps
  const [vm, setVm] = useState(0);
  useEffect(() => {
    if (!("setAppBadge" in navigator)) return;
    let alive = true;
    const load = () =>
      api
        .get<{ new: number }[]>("/api/voicemail")
        .then((all) => alive && setVm(all.reduce((a, b) => a + (b.new || 0), 0)))
        .catch(() => {});
    void load();
    const t = window.setInterval(load, 30000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);
  useEffect(() => {
    setBadge(missed + vm);
  }, [missed, vm]);

  const pageRef = useRef<HTMLDivElement>(null);
  const SETTINGS_PAGES: Page[] = ["users", "directory", "status", "adminsettings", "logs", "adminboard", "account", "features"];
  const current = SETTINGS_PAGES.includes(page) ? "settings" : page === "diag" ? (prevPage === "settings" ? "settings" : "phone") : page;

  // Fade the page area only (a remount would drop state in the sheets and banners); it never blocks input.
  useEffect(() => {
    if (!prefersReducedMotion()) pageRef.current?.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: 180 });
  }, [current]);

  return (
    <div className="flex h-full flex-col">
      {mode !== "kiosk" && (
      <header className="pt-safe border-b border-border bg-surface">
        <div className="mx-auto flex h-14 max-w-5xl items-center gap-3 px-4">
          <Logo />
          <nav className="ms-6 hidden gap-1 md:flex">
            {tabs.map((tab) => (
              <button
                key={tab.page}
                onClick={() => setPage(tab.page)}
                className={`rounded-lg px-3 py-2 text-sm font-medium ${current === tab.page ? "bg-surface-2 text-text" : "text-muted hover:text-text"}`}
              >
                <span className="relative">
                  {t(tab.label)}
                  {tab.page === "recents" && missed > 0 && <Badge n={missed} />}
                </span>
              </button>
            ))}
          </nav>
          <div className="ms-auto flex min-w-0 items-center gap-2">
            {mode === "simple" && !settingsUnlocked && <SimpleSettingsGate />}
            {mode !== "guest" && mode !== "simple" && <SearchButton className="!min-h-8 !px-2" />}
            {mode !== "guest" && <NotesInbox />}
            {mode !== "guest" && mode !== "simple" && (
            <button
              type="button"
              aria-label={t("nav.dnd")}
              aria-pressed={dnd}
              title={dnd ? t("nav.dndOn") : t("nav.dnd")}
              onClick={() => phone.setDnd(!dnd)}
              className={`flex h-8 w-8 items-center justify-center rounded-full ${dnd ? "bg-warn/20 text-warn" : "bg-surface-2 text-muted"}`}
            >
              {dnd ? <BellOff size={16} /> : <BellRing size={16} />}
            </button>
            )}
            {active && <span className="hidden truncate text-sm text-muted sm:inline">{active.label}</span>}
            <RegBadge />
            <AccountMenu go={setPage} />
          </div>
        </div>
      </header>
      )}
      {mode === "guest" && <GuestBanner />}

      {inCall && page !== "phone" && (
        // E2: return bar with mute + hang-up (#71)
        <div role="group" aria-label={t("nav.returnToCall")} className="flex items-center bg-ok text-white">
          <button onClick={() => setPage("phone")} className="flex-1 py-2 text-center text-sm font-medium">
            {t("nav.callInProgress")}
          </button>
          <PopOutButton className="!bg-white/20 !text-white" />
          <button
            type="button"
            aria-label={live?.muted ? t("call.unmute") : t("call.mute")}
            aria-pressed={!!live?.muted}
            onClick={() => phone.toggleMute()}
            className="mx-1 flex h-9 w-9 items-center justify-center rounded-full bg-white/20"
          >
            {live?.muted ? <MicOff size={18} /> : <Mic size={18} />}
          </button>
          <button type="button" aria-label={t("call.hangUp")} onClick={() => phone.hangup()} className="me-2 flex h-9 w-9 items-center justify-center rounded-full bg-danger">
            <PhoneOff size={18} />
          </button>
        </div>
      )}
      <MiniCallWindow />
      <SignInBanner />
      <AnnouncementBanner />

      {notice && (
        <div role="status" className="flex items-center gap-2 bg-warn/15 px-4 py-2 text-sm text-warn">
          <span className="flex-1">{notice}</span>
          <button aria-label={t("common.dismiss")} onClick={() => phone.dismissNotice()}>
            <X size={16} />
          </button>
        </div>
      )}

      {/* outside the h-full page, so the Call button is never pushed off-screen */}
      <DemoBanner />

      <main className="min-h-0 flex-1 overflow-y-auto overscroll-y-contain">
        <style>{MOTION_CSS}</style>
        <div ref={pageRef} className="mx-auto h-full max-w-5xl">
          {modeLoaded ? children : <div role="status" className="p-6 text-center text-sm text-muted">{t("shell.loading")}</div>}
        </div>
      </main>

      {!reduced && (
      <nav className="pb-safe border-t border-border bg-surface md:hidden">
        <div className="grid" style={{ gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))` }}>
          {tabs.map(({ page: p, label, icon: Icon }) => (
            <button
              key={p}
              onClick={() => setPage(p)}
              className={`flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${current === p ? "text-accent" : "text-muted"}`}
            >
              <span className="relative">
                <Icon size={22} />
                {p === "recents" && missed > 0 && <Badge n={missed} />}
              </span>
              {t(label)}
            </button>
          ))}
        </div>
      </nav>
      )}
      <AppLock />
    </div>
  );
}

function Badge({ n }: { n: number }) {
  const t = useT();
  return (
    <span
      aria-label={t("nav.missedBadge", { count: n })}
      className="absolute -top-1.5 -end-3 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] leading-none font-semibold text-white"
    >
      {n > 9 ? "9+" : n}
    </span>
  );
}
