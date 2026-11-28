import { Phone, Star, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { annotate, type FinishedCall, hasSomethingToSave, installInCallTools, usePostCall } from "../lib/callSession";
import { displayName, matchContact } from "../lib/contacts";
import { openAddContact } from "../lib/contactsStore";
import { formatDuration } from "../lib/format";
import { useT } from "../lib/i18n";
import { mosBand } from "../lib/quality";
import { toast } from "../lib/toast";
import { phone } from "../phone/engine";

/**
 * #72: the summary after a call (when Settings > In-call tools > After a call is on). Shows duration, a MOS badge,
 * a 1-5 rating and a note; saves through POST /api/history/annotate. The integrator mounts it once next to the
 * other app-level sheets; it installs the in-call tools itself.
 */
export default function PostCallSheet() {
  const fin = usePostCall((s) => s.pending);
  useEffect(() => installInCallTools(), []);
  return fin ? <Sheet key={fin.startedAtMs + fin.number} fin={fin} /> : null;
}

function Sheet({ fin }: { fin: FinishedCall }) {
  const t = useT();
  const close = usePostCall((s) => s.set);
  const [rating, setRating] = useState(0);
  const [note, setNote] = useState(fin.note);
  const [busy, setBusy] = useState(false);
  const name = displayName(fin.number, fin.name) || fin.number;
  const known = !!matchContact(fin.number);
  const band = fin.quality ? mosBand(fin.quality.mos) : null;
  const bandLabel = (b: "good" | "fair" | "poor") => (b === "good" ? t("post.band.good") : b === "fair" ? t("post.band.fair") : t("post.band.poor"));
  const dot = band === "good" ? "bg-green-500" : band === "fair" ? "bg-yellow-500" : "bg-red-500";

  const done = async (save: boolean, then?: () => void) => {
    if (save && hasSomethingToSave(fin, { note, rating })) {
      setBusy(true);
      try {
        await annotate(fin, { note, rating });
      } catch {
        toast(t("post.saveFailed"), { tone: "error" });
      }
    }
    close(null);
    then?.();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50">
      <button aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default" onClick={() => void done(true)} />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("post.title", { name })}
        className="relative w-full max-w-md rounded-t-2xl bg-surface p-5 pb-8 text-text"
      >
        <div className="truncate text-xl font-medium">{t("post.title", { name })}</div>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
          <span className="tabular-nums">{t("post.duration", { duration: formatDuration(fin.durationS) })}</span>
          {fin.quality && band && (
            <span
              role="img"
              aria-label={t("post.quality", { band: bandLabel(band), mos: fin.quality.mos })}
              title={t("post.quality", { band: bandLabel(band), mos: fin.quality.mos })}
              className="flex items-center gap-1.5 rounded-full bg-surface-2 px-2 py-0.5 text-xs font-medium text-text"
            >
              <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden="true" />
              {t("post.qualityBadge", { mos: fin.quality.mos })}
            </span>
          )}
        </div>

        <div role="group" aria-label={t("post.rating")} className="mt-4 flex gap-1">
          {[1, 2, 3, 4, 5].map((n) => (
            <button
              key={n}
              aria-label={t("post.star", { n })}
              aria-pressed={rating === n}
              className={`p-1 ${n <= rating ? "text-accent" : "text-muted"}`}
              onClick={() => setRating(rating === n ? 0 : n)}
            >
              <Star size={30} fill={n <= rating ? "currentColor" : "none"} />
            </button>
          ))}
        </div>

        <label className="label mt-4" htmlFor="post-note">
          {t("post.note")}
        </label>
        <textarea id="post-note" aria-label={t("post.note")} className="input min-h-20" maxLength={1000} placeholder={t("post.notePlaceholder")} value={note} onChange={(e) => setNote(e.target.value)} />

        <div className="mt-4 grid grid-cols-2 gap-2">
          {!known && (
            <button className="btn-ghost" onClick={() => void done(true, () => openAddContact({ number: fin.number, name: fin.name }))}>
              <UserPlus size={18} /> {t("post.addContact")}
            </button>
          )}
          <button className="btn-ghost" onClick={() => void done(true, () => void phone.dial(fin.number, fin.profileId))}>
            <Phone size={18} /> {t("post.callAgain")}
          </button>
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <button className="btn-ghost" disabled={busy} onClick={() => void done(false)}>
            {t("post.skip")}
          </button>
          <button className="btn-primary" disabled={busy} onClick={() => void done(true)}>
            {busy ? t("post.saving") : t("post.save")}
          </button>
        </div>
      </div>
    </div>
  );
}
