import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
import { buttonsFor, keyOf, pagePress, pageRelease, usePageSession, usePaging } from "../lib/paging";
import { useT } from "../lib/i18n";
import { useApp } from "../store";
import PageButton from "./PageButton";

/** Best-effort headset / media-key support: "togglemicrophone" (Chrome) presses the first button, or releases the held one. */
function useMediaSession(profileId: number | null) {
  useEffect(() => {
    const ms = typeof navigator !== "undefined" ? navigator.mediaSession : undefined;
    if (!ms || profileId === null) return;
    const action = "togglemicrophone" as MediaSessionAction;
    try {
      ms.setActionHandler(action, () => {
        if (usePageSession.getState().s?.holding) return pageRelease();
        const b = buttonsFor(usePaging.getState(), profileId)[0];
        if (b) void pagePress(profileId, b);
      });
    } catch {
      return; // not supported here
    }
    return () => {
      try {
        ms.setActionHandler(action, null);
      } catch {
        /* ignore */
      }
    };
  }, [profileId]);
}

/** The page buttons of the active line (its own plus household ones). Big stack on the phone screen, chips when `compact`. */
export default function PageButtonsStrip({ compact = false }: { compact?: boolean }) {
  const t = useT();
  const profileId = useApp((s) => s.activeProfileId);
  const loaded = usePaging((s) => s.loaded);
  const buttons = usePaging(useShallow((s) => buttonsFor(s, profileId)));
  useEffect(() => {
    void usePaging.getState().load().catch(() => {});
  }, []);
  useMediaSession(buttons.length ? profileId : null);
  if (!loaded || profileId === null || buttons.length === 0) return null;

  if (compact)
    return (
      <div role="group" aria-label={t("paging.title")} className="-mx-4 mb-1 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none]">
        {buttons.map((b) => (
          <PageButton key={keyOf(profileId, b)} profileId={profileId} button={b} compact />
        ))}
      </div>
    );
  return (
    <div role="group" aria-label={t("paging.title")} className="mb-2 grid grid-cols-2 gap-2 [&>:last-child:nth-child(odd)]:col-span-2">
      {buttons.map((b) => (
        <PageButton key={keyOf(profileId, b)} profileId={profileId} button={b} />
      ))}
    </div>
  );
}
