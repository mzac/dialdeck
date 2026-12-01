import { useEffect, useState } from "react";
import { type MessageKey, useT } from "../lib/i18n";
import { uget, uset } from "../lib/storage";
import notes from "../whatsnew.json";

declare const __APP_VERSION__: string;
const SEEN = "whatsnew.seen";

/** `items` are message keys (shell.whatsnew.*), so the notes follow the language. */
type Release = { version: string; items: string[] };
const releases = notes.releases as Release[];

/** The notes for `version` (a release like "1.1.0" or "v1.1.0"), or null when there are none (e.g. a dev build). */
export function notesFor(version: string): Release | null {
  const v = version.replace(/^v/, "");
  return releases.find((r) => r.version === v) ?? null;
}

/**
 * After a version change, show what's new once per user and version. A first-ever sign-in only records the version (no
 * sheet for brand-new users). Mount once, inside the signed-in app.
 */
export default function WhatsNew({ version = typeof __APP_VERSION__ === "string" ? __APP_VERSION__ : "dev" }: { version?: string }) {
  const t = useT();
  const [open, setOpen] = useState(() => {
    const rel = notesFor(version);
    if (!rel) return false;
    const seen = uget(SEEN);
    if (seen === rel.version) return false;
    // null = no record yet. Someone upgrading from 1.0.1 has older per-user keys, so they are not new to DialDeck.
    return seen !== null || uget("recentsSeen") !== null || uget("profile") !== null;
  });
  useEffect(() => {
    // recorded in an effect, not the initializer: StrictMode runs initializers twice
    const rel = notesFor(version);
    if (rel && uget(SEEN) !== rel.version) uset(SEEN, rel.version);
  }, [version]);
  const rel = notesFor(version);
  if (!open || !rel) return null;
  const title = t("onboarding.whatsNew.title", { version: rel.version });
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center">
      <button aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default" onClick={() => setOpen(false)} />
      <div role="dialog" aria-modal="true" aria-label={title} className="relative max-h-[85vh] w-full max-w-md space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-5 pb-8 sm:rounded-2xl">
        <h2 className="text-lg font-medium">{title}</h2>
        <ul className="list-disc space-y-2 ps-5 text-sm">
          {rel.items.map((i) => (
            <li key={i}>{t(i as MessageKey)}</li>
          ))}
        </ul>
        <button type="button" className="btn-primary w-full" onClick={() => setOpen(false)}>
          {t("onboarding.whatsNew.close")}
        </button>
      </div>
    </div>
  );
}
