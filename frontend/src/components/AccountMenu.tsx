import { LogOut, Settings, User } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAccount } from "../lib/account";
import { useT } from "../lib/i18n";
import { signOutNow } from "../lib/signOut";
import { usePhone } from "../phone/engine";
import { allowedPages, useMode, useModeStore } from "../lib/modes";
import { type Page, useApp } from "../store";
import UserAvatar from "./UserAvatar";

/**
 * Desktop (>= md) account menu in the header: the avatar and username open a small `role="menu"` with Your account,
 * Settings and Sign out. Esc closes it and returns focus to the button; Up/Down/Home/End move between items.
 * Sign out is the same as Settings: disconnect then log out, asking first during a call.
 */
export default function AccountMenu({ go }: { go: (p: Page) => void }) {
  const t = useT();
  const user = useApp((s) => s.user);
  const display = useAccount((s) => s.info?.display_name);
  const inCall = !!usePhone((s) => s.call && s.call.state !== "ended");
  // simple / guest / kiosk reach only some pages (Settings sits behind the mode gate): offer only those
  const allowed = allowedPages(useMode(), useModeStore((s) => s.settingsUnlocked));
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  const close = (refocus = true) => {
    setOpen(false);
    setConfirm(false);
    if (refocus) button.current?.focus();
  };
  const items = () => [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];

  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
    const away = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) close(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      close();
      return;
    }
    const list = items();
    if (list.length === 0) return;
    const i = list.indexOf(document.activeElement as HTMLElement);
    if (e.key === "ArrowDown") list[(i + 1) % list.length]!.focus();
    else if (e.key === "ArrowUp") list[(i - 1 + list.length) % list.length]!.focus();
    else if (e.key === "Home") list[0]!.focus();
    else if (e.key === "End") list[list.length - 1]!.focus();
    else if (e.key === "Tab") return close(false);
    else return;
    e.preventDefault();
  };

  const pick = (p: Page) => {
    close(false);
    go(p);
  };
  const signOut = () => {
    if (inCall && !confirm) return setConfirm(true);
    void signOutNow(inCall);
  };

  if (!user) return null;
  const name = display || user.username;
  const itemCls = "flex min-h-10 w-full items-center gap-2 rounded-lg px-3 text-start text-sm hover:bg-surface-2 focus:bg-surface-2 focus:outline-none";
  return (
    <div ref={root} role="presentation" className="relative hidden md:block" onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("nav.accountMenu", { username: user.username })}
        onClick={() => (open ? close() : setOpen(true))}
        className="flex min-h-8 items-center gap-2 rounded-full bg-surface-2 py-0.5 ps-0.5 pe-3 text-sm active:bg-surface-3"
      >
        <UserAvatar size={28} />
        <span className="max-w-32 truncate">{user.username}</span>
      </button>
      {open && (
        <div ref={menu} role="menu" aria-label={t("nav.accountMenu", { username: user.username })} className="card absolute end-0 top-full z-30 mt-2 w-60 space-y-1 p-1 shadow-xl">
          <div className="px-3 py-2">
            <div className="truncate text-sm font-medium">{name}</div>
            {name !== user.username && <div className="truncate text-xs text-muted">{user.username}</div>}
          </div>
          <div aria-hidden="true" className="border-t border-border" />
          {(!allowed || allowed.includes("account")) && (
            <button type="button" role="menuitem" className={itemCls} onClick={() => pick("account")}>
              <User size={16} aria-hidden="true" className="text-muted" /> {t("account.title")}
            </button>
          )}
          {(!allowed || allowed.includes("settings")) && (
            <button type="button" role="menuitem" className={itemCls} onClick={() => pick("settings")}>
              <Settings size={16} aria-hidden="true" className="text-muted" /> {t("nav.settings")}
            </button>
          )}
          <button type="button" role="menuitem" className={`${itemCls} text-danger`} aria-label={t("settings.signOutAria")} onClick={signOut}>
            <LogOut size={16} aria-hidden="true" /> {t("settings.signOut")}
          </button>
          {confirm && inCall && (
            <div role="alertdialog" aria-label={t("settings.signOutCall")} className="space-y-2 rounded-lg bg-surface-2 p-3">
              <p className="text-sm">{t("settings.signOutCall")}</p>
              <div className="flex gap-2">
                <button type="button" className="btn-danger min-h-9 flex-1 text-sm" onClick={() => void signOutNow(true)}>
                  {t("settings.signOutConfirm")}
                </button>
                <button type="button" className="btn-ghost min-h-9 flex-1 text-sm" onClick={() => setConfirm(false)}>
                  {t("settings.signOutCancel")}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
