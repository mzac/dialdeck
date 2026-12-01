import { Megaphone, Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useT } from "../../lib/i18n";
import { DEFAULT_DELAY_MS, getDelayMs, MAX_PER_LINE, setDelayMs, usePaging, type PageButton } from "../../lib/paging";
import { toast } from "../../lib/toast";
import { useApp } from "../../store";
import { AdminBadge, SaveStatus, SettingsCard } from "./ui";

type Draft = { id: number | null; label: string; target: string };

/** Inline add/edit form shared by the per-line list and the household list. */
function Editor({ draft, onSave, onCancel }: { draft: Draft; onSave: (d: Draft) => Promise<void>; onCancel: () => void }) {
  const t = useT();
  const [label, setLabel] = useState(draft.label);
  const [target, setTarget] = useState(draft.target);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const ok = label.trim() !== "" && target.trim() !== "";
  return (
    <form
      className="space-y-2 rounded-xl bg-surface-2 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ok) return;
        setBusy(true);
        setError("");
        onSave({ ...draft, label, target })
          .catch((err: Error) => {
            setError(err.message || t("settings.paging.saveFailed"));
            setBusy(false);
          });
      }}
    >
      <div>
        <label className="label" htmlFor="pg-label">
          {t("settings.paging.label")}
        </label>
        <input id="pg-label" className="input" maxLength={64} value={label} onChange={(e) => setLabel(e.target.value)} />
      </div>
      <div>
        <label className="label" htmlFor="pg-target">
          {t("settings.paging.target")}
        </label>
        <input
          id="pg-target"
          className="input"
          dir="ltr"
          maxLength={64}
          autoComplete="off"
          aria-describedby="pg-target-hint"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        />
        <p id="pg-target-hint" className="mt-1 text-xs text-muted">
          {t("settings.paging.targetHint")}
        </p>
      </div>
      <SaveStatus msg={error ? { ok: false, text: error } : null} />
      <div className="flex justify-end gap-2">
        <button type="button" className="btn-ghost" onClick={onCancel}>
          {t("settings.paging.cancel")}
        </button>
        <button type="submit" className="btn-primary" disabled={busy || !ok}>
          {t("settings.paging.save")}
        </button>
      </div>
    </form>
  );
}

function Row({ b, onEdit, onRemove }: { b: PageButton; onEdit?: () => void; onRemove?: () => void }) {
  const t = useT();
  return (
    <li className="flex min-h-12 items-center gap-2 py-1.5">
      <span className="min-w-0 flex-1 text-start">
        <span className="block truncate">{b.label}</span>
        <span dir="ltr" className="block truncate text-start text-sm text-muted">
          {b.target}
        </span>
      </span>
      {onEdit && (
        <button type="button" className="p-2 text-muted" aria-label={t("settings.paging.edit", { label: b.label })} onClick={onEdit}>
          <Pencil size={18} />
        </button>
      )}
      {onRemove && (
        <button type="button" className="p-2 text-muted" aria-label={t("settings.paging.remove", { label: b.label })} onClick={onRemove}>
          <Trash2 size={18} />
        </button>
      )}
    </li>
  );
}

/** Settings > Intercom / Page: buttons per line, the hang-up delay (this device), and for admins the household buttons. */
export default function PagingSection() {
  const t = useT();
  const { profiles, user } = useApp();
  const { buttons, shared, load, add, edit, remove, addHousehold, editHousehold, removeHousehold } = usePaging();
  const [lineId, setLineId] = useState<number | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [hdraft, setHdraft] = useState<Draft | null>(null);
  const [err, setErr] = useState("");
  const [delay, setDelay] = useState(String(getDelayMs() / 1000));
  const line = lineId ?? profiles[0]?.id ?? null;
  const mine = buttons.filter((b) => b.profile_id === line);

  useEffect(() => {
    load(true).catch(() => setErr(t("settings.paging.loadFailed")));
  }, [load, t]);

  const fail = (e: Error) => setErr(e.message || t("settings.paging.saveFailed"));
  const del = (b: PageButton, fn: (id: number) => Promise<void>) =>
    void fn(b.id)
      .then(() => toast(t("settings.paging.removed", { label: b.label })))
      .catch(fail);

  return (
    <SettingsCard title={t("settings.paging.title")} icon={Megaphone} help={t("settings.paging.intro")}>
      <SaveStatus msg={err ? { ok: false, text: err } : null} />

      {profiles.length > 1 && (
        <div>
          <label className="label" htmlFor="pg-line">
            {t("settings.paging.line")}
          </label>
          <select id="pg-line" className="input" value={line ?? ""} onChange={(e) => { setLineId(Number(e.target.value)); setDraft(null); }}>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>
      )}

      {line !== null && (
        <div>
          {mine.length === 0 && !draft && <p className="text-sm text-muted">{t("settings.paging.empty")}</p>}
          <ul className="divide-y divide-border">
            {mine.map((b) =>
              draft?.id === b.id ? (
                <li key={b.id}>
                  <Editor draft={draft} onCancel={() => setDraft(null)} onSave={async (d) => { await edit(b.id, d.label, d.target); setDraft(null); }} />
                </li>
              ) : (
                <Row key={b.id} b={b} onEdit={() => setDraft({ id: b.id, label: b.label, target: b.target })} onRemove={() => del(b, remove)} />
              ),
            )}
          </ul>
          {draft?.id === null && (
            <Editor draft={draft} onCancel={() => setDraft(null)} onSave={async (d) => { await add(line, d.label, d.target); setDraft(null); }} />
          )}
          {!draft && (
            <button
              type="button"
              className="btn-ghost mt-2 gap-1"
              disabled={mine.length >= MAX_PER_LINE}
              onClick={() => setDraft({ id: null, label: "", target: "" })}
            >
              <Plus size={16} aria-hidden="true" />
              {mine.length >= MAX_PER_LINE ? t("settings.paging.full") : t("settings.paging.add")}
            </button>
          )}
        </div>
      )}

      <div>
        <label className="label" htmlFor="pg-delay">
          {t("settings.paging.delay")}
        </label>
        <input
          id="pg-delay"
          className="input w-28"
          type="number"
          inputMode="decimal"
          min={0}
          max={30}
          step={0.5}
          value={delay}
          onChange={(e) => {
            setDelay(e.target.value);
            const n = Number(e.target.value);
            if (e.target.value !== "" && Number.isFinite(n)) setDelayMs(n * 1000);
          }}
          onBlur={() => e0(delay, setDelay)}
        />
        <p className="mt-1 text-xs text-muted">{t("settings.paging.delayHint")}</p>
      </div>

      {(shared.length > 0 || user?.role === "admin") && (
        <div className="space-y-2 border-t border-border pt-3">
          <h4 className="flex items-center gap-2 font-medium">
            {user?.role === "admin" ? t("settings.paging.household") : t("settings.paging.shared")}
            {user?.role === "admin" && <AdminBadge />}
          </h4>
          {user?.role === "admin" && <p className="text-sm text-muted">{t("settings.paging.householdIntro")}</p>}
          <ul className="divide-y divide-border">
            {shared.map((b) =>
              user?.role === "admin" && hdraft?.id === b.id ? (
                <li key={b.id}>
                  <Editor draft={hdraft} onCancel={() => setHdraft(null)} onSave={async (d) => { await editHousehold(b.id, d.label, d.target); setHdraft(null); }} />
                </li>
              ) : user?.role === "admin" ? (
                <Row key={b.id} b={b} onEdit={() => setHdraft({ id: b.id, label: b.label, target: b.target })} onRemove={() => del(b, removeHousehold)} />
              ) : (
                <Row key={b.id} b={b} />
              ),
            )}
          </ul>
          {user?.role === "admin" &&
            (hdraft?.id === null ? (
              <Editor draft={hdraft} onCancel={() => setHdraft(null)} onSave={async (d) => { await addHousehold(d.label, d.target); setHdraft(null); }} />
            ) : (
              !hdraft && (
                <button type="button" className="btn-ghost gap-1" disabled={shared.length >= MAX_PER_LINE} onClick={() => setHdraft({ id: null, label: "", target: "" })}>
                  <Plus size={16} aria-hidden="true" />
                  {t("settings.paging.add")}
                </button>
              )
            ))}
        </div>
      )}
    </SettingsCard>
  );
}

/** Normalise the delay field on blur (empty or invalid goes back to the default). */
function e0(v: string, set: (s: string) => void) {
  const n = Number(v);
  if (v === "" || !Number.isFinite(n)) {
    setDelayMs(DEFAULT_DELAY_MS);
    set(String(DEFAULT_DELAY_MS / 1000));
  } else set(String(getDelayMs() / 1000));
}
