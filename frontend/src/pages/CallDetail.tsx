// Every call with one number (#78): when, line, duration, quality, rating, note, tags. Opened from Recents and
// ContactDetail: <CallDetail number name onBack />.
import { ArrowLeft, Flag, Pencil, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing } from "lucide-react";
import { useEffect, useState } from "react";
import { formatDate, formatDuration, formatTime } from "../lib/format";
import { callsWithNumber, type HistoryCall, patchCall } from "../lib/historyApi";
import { type MessageKey, useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import Ltr from "../components/Ltr";
import { phone, usePhone } from "../phone/engine";

const DISPOSITIONS: Record<string, MessageKey> = {
  answered: "history.disposition.answered",
  missed: "history.disposition.missed",
  busy: "history.disposition.busy",
  failed: "history.disposition.failed",
  cancelled: "history.disposition.cancelled",
  answered_elsewhere: "history.disposition.answered_elsewhere",
  blocked: "history.disposition.blocked",
  screened: "history.disposition.screened",
  quiet: "history.disposition.quiet",
};

export default function CallDetail({ number, name, onBack }: { number: string; name?: string; onBack: () => void }) {
  const t = useT();
  const reg = usePhone((s) => s.reg);
  const [res, setRes] = useState<{ number: string; rows: HistoryCall[] | null } | null>(null);
  const calls = res?.number === number ? res.rows : null;
  const failed = res?.number === number && res.rows === null;
  const setCalls = (f: (cur: HistoryCall[] | null) => HistoryCall[] | null) =>
    setRes((r) => (r?.number === number ? { number, rows: f(r.rows) } : r));

  useEffect(() => {
    let live = true;
    callsWithNumber(number)
      .then((rows) => live && setRes({ number, rows }))
      .catch(() => live && setRes({ number, rows: null }));
    return () => {
      live = false;
    };
  }, [number]);

  const update = async (id: number, patch: Parameters<typeof patchCall>[1]) => {
    try {
      const row = await patchCall(id, patch);
      setCalls((cur) => cur?.map((c) => (c.id === id ? row : c)) ?? cur);
    } catch {
      toast(t("history.detail.saveFailed"), { tone: "error" });
    }
  };

  const talk = (calls ?? []).reduce((n, c) => n + c.seconds, 0);
  const title = name || number || t("history.detail.unknown");

  return (
    <div className="mx-auto max-w-2xl p-4">
      <button onClick={onBack} className="mb-3 flex items-center gap-1 text-sm text-muted">
        <ArrowLeft size={16} className="rtl:rotate-180" /> {t("history.detail.back")}
      </button>
      <div className="mb-4 flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-xl font-semibold">{title}</h1>
          {name && <Ltr as="div" className="truncate text-sm text-muted">{number}</Ltr>}
          {calls && calls.length > 0 && (
            <div className="text-xs text-muted">
              {t("history.detail.calls", { n: calls.length })} · {t("history.detail.totalTime", { time: formatDuration(talk) })}
            </div>
          )}
        </div>
        {number && (
          <button
            aria-label={t("history.detail.call", { who: title })}
            disabled={reg !== "registered"}
            onClick={() => void phone.dialConfirm(number)}
            className="p-2 text-ok disabled:opacity-40"
          >
            <Phone size={22} />
          </button>
        )}
      </div>

      {failed && <p className="py-8 text-center text-danger">{t("history.detail.error")}</p>}
      {!failed && res?.number !== number && <p className="py-8 text-center text-muted">{t("history.detail.loading")}</p>}
      {calls?.length === 0 && <p className="py-8 text-center text-muted">{t("history.detail.empty")}</p>}

      <ul className="space-y-3">
        {calls?.map((c) => (
          <CallItem key={c.id} call={c} onPatch={(p) => update(c.id, p)} />
        ))}
      </ul>
    </div>
  );
}

function CallItem({ call: c, onPatch }: { call: HistoryCall; onPatch: (p: { note?: string; follow_up?: boolean }) => Promise<void> }) {
  const t = useT();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(c.note);
  const missed = c.disposition === "missed";
  const Icon = missed ? PhoneMissed : c.direction === "in" ? PhoneIncoming : PhoneOutgoing;
  const when = `${formatDate(c.started_at)} ${formatTime(c.started_at)}`;
  const status = c.disposition ? t(DISPOSITIONS[c.disposition] ?? "history.disposition.failed") : t("history.disposition.open");
  return (
    <li className="card space-y-2 p-3">
      <div className="flex items-center gap-2">
        <Icon size={18} className={missed ? "text-danger" : "text-muted"} aria-label={t(c.direction === "in" ? "history.detail.in" : "history.detail.out")} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium">
            {formatDate(c.started_at)} · {formatTime(c.started_at)}
          </div>
          <div className="truncate text-xs text-muted">
            {status} · {t("history.detail.line", { label: c.profile_label })}
          </div>
        </div>
        <button
          aria-pressed={c.follow_up}
          aria-label={t("recents.detail.followUpFor", { when })}
          title={c.follow_up ? t("history.detail.followUpOn") : t("history.detail.followUp")}
          onClick={() => void onPatch({ follow_up: !c.follow_up })}
          className={`p-2 ${c.follow_up ? "text-accent" : "text-muted"}`}
        >
          <Flag size={18} fill={c.follow_up ? "currentColor" : "none"} />
        </button>
      </div>

      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
        {c.seconds > 0 && <span>{t("history.detail.duration", { time: formatDuration(c.seconds) })}</span>}
        {c.mos !== null && <span>{t("history.detail.mos", { mos: c.mos.toFixed(1) })}</span>}
        {c.rating !== null && <span aria-label={t("history.detail.rating", { n: c.rating })}>{"★".repeat(c.rating)}</span>}
      </div>

      {c.tags.length > 0 && (
        <ul className="flex flex-wrap gap-1">
          {c.tags.map((tag) => (
            <li key={tag} className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">
              {tag}
            </li>
          ))}
        </ul>
      )}

      {editing ? (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            void onPatch({ note: draft.trim() }).then(() => setEditing(false));
          }}
        >
          <textarea
            className="input min-h-20 w-full"
            maxLength={1000}
            value={draft}
            placeholder={t("history.detail.notePlaceholder")}
            aria-label={t("history.detail.notePlaceholder")}
            onChange={(e) => setDraft(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <button type="button" className="px-3 py-1.5 text-sm text-muted" onClick={() => setEditing(false)}>
              {t("history.detail.cancel")}
            </button>
            <button className="btn-primary px-3 py-1.5 text-sm">{t("history.detail.save")}</button>
          </div>
        </form>
      ) : (
        <div className="flex items-start gap-2">
          <p className="min-w-0 flex-1 text-sm whitespace-pre-wrap">{c.note}</p>
          <button
            aria-label={t("recents.detail.noteFor", { action: c.note ? t("history.detail.editNote") : t("history.detail.addNote"), when })}
            className="flex shrink-0 items-center gap-1 text-xs text-muted"
            onClick={() => {
              setDraft(c.note);
              setEditing(true);
            }}
          >
            <Pencil size={14} /> {c.note ? t("history.detail.editNote") : t("history.detail.addNote")}
          </button>
        </div>
      )}
    </li>
  );
}
