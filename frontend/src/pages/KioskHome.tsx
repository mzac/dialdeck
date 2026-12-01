import { Lock, Maximize } from "lucide-react";
import { useEffect, useState } from "react";
import FavoriteTiles from "../components/FavoriteTiles";
import ModeCall from "../components/ModeCall";
import ModeGate from "../components/ModeGate";
import PageButtonsStrip from "../components/PageButtonsStrip";
import { useT } from "../lib/i18n";
import { usePageSession } from "../lib/paging";
import { keepAwake, setDeviceKiosk, useModeStore } from "../lib/modes";
import { usePhone } from "../phone/engine";
import { useApp } from "../store";

/**
 * Kiosk home (#199): a favorites grid and the intercom buttons, nothing else (no tabs, no search, no settings). The
 * screen stays awake. Leaving needs the PIN or the account password. A kiosk the SERVER set (admin mode) can only be left
 * by signing out; a kiosk started on this device (Settings) ends with the flag. Incoming calls use the normal screen.
 */
export default function KioskHome() {
  const t = useT();
  const call = usePhone((s) => s.call);
  const favorites = useApp((s) => s.favorites);
  const serverKiosk = useModeStore((s) => s.server?.mode === "kiosk");
  const [exiting, setExiting] = useState(false);
  const logout = useApp((s) => s.logout);

  useEffect(() => keepAwake(), []);

  // a walkie-talkie page is a call too: the held button must stay mounted, or releasing it would never reach it
  const paging = usePageSession((s) => s.s !== null);
  const live = !paging && call && call.state !== "incoming" && call.state !== "ended";
  const canFullscreen = typeof document !== "undefined" && !!document.documentElement.requestFullscreen;

  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col gap-4 p-4">
      <div className="flex items-center gap-2">
        <h1 className="flex-1 text-2xl font-semibold">{t("modes.kiosk.title")}</h1>
        {canFullscreen && (
          <button type="button" aria-label={t("modes.kiosk.fullscreen")} className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-2 text-muted" onClick={() => void document.documentElement.requestFullscreen().catch(() => {})}>
            <Maximize size={18} />
          </button>
        )}
        <button
          type="button"
          aria-label={serverKiosk ? t("modes.kiosk.exitSignOut") : t("modes.kiosk.exit")}
          className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-2 text-muted"
          onClick={() => setExiting(true)}
        >
          <Lock size={18} />
        </button>
      </div>

      {live ? (
        <ModeCall big />
      ) : (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto">
          {favorites.length === 0 ? <p className="py-8 text-center text-muted">{t("modes.kiosk.empty")}</p> : <FavoriteTiles columns="grid-cols-2 md:grid-cols-3" />}
          <section aria-label={t("modes.kiosk.intercom")}>
            <PageButtonsStrip />
          </section>
        </div>
      )}

      {exiting && (
        <ModeGate
          title={serverKiosk ? t("modes.kiosk.exitSignOut") : t("modes.kiosk.exit")}
          intro={serverKiosk ? t("modes.kiosk.signOutIntro") : t("modes.kiosk.exitIntro")}
          onClose={() => setExiting(false)}
          onVerified={() => {
            setExiting(false);
            if (serverKiosk) void logout();
            else setDeviceKiosk(false);
          }}
        />
      )}
    </div>
  );
}
