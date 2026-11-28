import { Pencil, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useT } from "../../lib/i18n";
import { SLOT_DIGITS, useSpeedDial } from "../../lib/speedDial";
import { toast } from "../../lib/toast";

/** Bottom sheet to assign (or change) one speed-dial slot. Used by Settings and by the dialer's empty-slot long-press. */
export function SpeedDialSheet({ digit, initialNumber = "", onClose }: { digit: number; initialNumber?: string; onClose: () => void }) {
  const t = useT();
  const slot = useSpeedDial((s) => s.slots[digit]);
  const save = useSpeedDial((s) => s.save);
  const [label, setLabel] = useState(slot?.label ?? "");
  const [number, setNumber] = useState(slot?.number ?? initialNumber);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => ref.current?.focus(), []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!number.trim()) return;
    // the same charset the server and the outbound dialplan accept (no user@host: the line's own PBX is called)
    if (!/^[0-9A-Za-z+*#]{1,64}$/.test(number.replace(/[\s().-]/g, ""))) {
      setError(t("dialer.speed.badNumber"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      await save(digit, label, number);
      toast(t("dialer.speed.saved", { digit }), { tone: "success" });
      onClose();
    } catch (err) {
      setError((err as Error).message || t("dialer.speed.saveFailed"));
      setBusy(false);
    }
  };

  return (
    <div role="presentation" className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center" onClick={(e) => e.target === e.currentTarget && onClose()} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <form
        role="dialog"
        aria-label={t("dialer.speed.assignTitle", { digit })}
        className="pb-safe w-full max-w-md space-y-3 rounded-t-2xl bg-surface p-4 md:rounded-2xl"
        onSubmit={(e) => void submit(e)}
      >
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">{t("dialer.speed.assignTitle", { digit })}</h2>
          <button type="button" aria-label={t("common.close")} className="p-2 text-muted" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div>
          <label className="label" htmlFor={`sd-number-${digit}`}>
            {t("dialer.speed.number")}
          </label>
          <input
            id={`sd-number-${digit}`}
            ref={ref}
            className="input"
            dir="ltr"
            type="text"
            inputMode="tel"
            autoComplete="off"
            maxLength={64}
            value={number}
            onChange={(e) => setNumber(e.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor={`sd-label-${digit}`}>
            {t("dialer.speed.name")}
          </label>
          <input id={`sd-label-${digit}`} className="input" maxLength={64} value={label} onChange={(e) => setLabel(e.target.value)} />
        </div>
        {error && <p className="text-sm text-danger">{error}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>
            {t("dialer.speed.cancel")}
          </button>
          <button type="submit" className="btn-primary" disabled={busy || !number.trim()}>
            {t("dialer.speed.save")}
          </button>
        </div>
      </form>
    </div>
  );
}

/** Settings > Speed dial: the eight slots behind long-pressing 2-9 on the dialer. */
export default function SpeedDialSection() {
  const t = useT();
  const { slots, load, clear } = useSpeedDial();
  const [editing, setEditing] = useState<number | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    load(true).catch(() => setErr(t("settings.speedDial.loadFailed")));
  }, [load, t]);

  return (
    <section className="card space-y-3 p-4" aria-labelledby="speed-dial-title">
      <div>
        <h2 id="speed-dial-title" className="font-medium">
          {t("settings.speedDial.title")}
        </h2>
        <p className="mt-1 text-sm text-muted">{t("settings.speedDial.intro")}</p>
      </div>
      {err && <p className="text-sm text-danger">{err}</p>}
      <ul className="divide-y divide-border">
        {SLOT_DIGITS.map((digit) => {
          const s = slots[digit];
          return (
            <li key={digit} className="flex min-h-12 items-center gap-3 py-1.5">
              <span aria-hidden="true" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface-2 font-medium">
                {digit}
              </span>
              <span className="min-w-0 flex-1 text-start">
                {s ? (
                  <>
                    <span className="block truncate">{s.label || s.number}</span>
                    {s.label && (
                      <span dir="ltr" className="block truncate text-start text-sm text-muted">
                        {s.number}
                      </span>
                    )}
                  </>
                ) : (
                  <span className="text-muted">{t("settings.speedDial.empty")}</span>
                )}
              </span>
              <button
                type="button"
                className="p-2 text-muted"
                aria-label={t(s ? "settings.speedDial.edit" : "settings.speedDial.assign", { digit })}
                onClick={() => setEditing(digit)}
              >
                {s ? <Pencil size={18} /> : <Plus size={18} />}
              </button>
              {s && (
                <button
                  type="button"
                  className="p-2 text-muted"
                  aria-label={t("settings.speedDial.clear", { digit })}
                  onClick={() =>
                    void clear(digit)
                      .then(() => toast(t("settings.speedDial.cleared", { digit })))
                      .catch((e: Error) => setErr(e.message))
                  }
                >
                  <Trash2 size={18} />
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {editing !== null && <SpeedDialSheet digit={editing} onClose={() => setEditing(null)} />}
    </section>
  );
}
