import { ChevronLeft, Plus, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../store";
import { LABELS, type NumberLabel } from "../lib/contactsStore";
import { useT } from "../lib/i18n";

type Entry = { id: number; name: string; company: string; notes: string; numbers: { label: NumberLabel; number: string }[] };
type Draft = { id: number | null; name: string; company: string; notes: string; numbers: { label: NumberLabel; number: string }[] };
const blank = (): Draft => ({ id: null, name: "", company: "", notes: "", numbers: [{ label: "work", number: "" }] });

/** Admin page: the household directory every user sees read-only (plumber, school, shared extensions). */
export default function AdminDirectory() {
  const t = useT();
  const [rows, setRows] = useState<Entry[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setRows((await api.get<{ shared: Entry[] }>("/api/directory")).shared);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const save = async () => {
    if (!draft) return;
    setError("");
    const body = { name: draft.name.trim(), company: draft.company.trim(), notes: draft.notes.trim(), numbers: draft.numbers.filter((n) => n.number.trim()) };
    try {
      if (draft.id === null) await api.post("/api/admin/directory/shared", body);
      else await api.put(`/api/admin/directory/shared/${draft.id}`, body);
      setDraft(null);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const remove = async (e: Entry) => {
    if (!window.confirm(t("directory.admin.confirmDelete", { name: e.name }))) return;
    try {
      await api.del(`/api/admin/directory/shared/${e.id}`);
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex items-center gap-2">
        <button onClick={() => useApp.getState().setPage("settings")} className="-ms-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft className="rtl:-scale-x-100" />
        </button>
        <h1 className="flex-1 text-lg font-semibold">{t("directory.admin.title")}</h1>
        <button aria-label={t("directory.admin.add")} className="btn-primary p-2.5" onClick={() => setDraft(blank())}>
          <Plus size={20} />
        </button>
      </div>
      <p className="mb-3 text-sm text-muted">{t("directory.admin.intro")}</p>
      {error && <p className="mb-2 text-sm text-danger">{error}</p>}
      {rows.length === 0 && <p className="py-6 text-center text-muted">{t("directory.admin.none")}</p>}
      <ul className="card divide-y divide-border overflow-hidden">
        {rows.map((r) => (
          <li key={r.id} className="flex items-center gap-2 px-3 py-2.5">
            <button className="min-w-0 flex-1 text-left" onClick={() => setDraft({ ...r })}>
              <span className="block truncate font-medium">{r.name}</span>
              <span className="block truncate text-xs text-muted">{r.numbers.map((n) => n.number).join(", ")}</span>
            </button>
            <button aria-label={t("directory.admin.deleteAria", { name: r.name })} className="p-2 text-danger" onClick={() => void remove(r)}>
              <Trash2 size={18} />
            </button>
          </li>
        ))}
      </ul>
      {draft && (
        <div role="presentation" className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center" onClick={(e) => e.target === e.currentTarget && setDraft(null)} onKeyDown={(e) => e.key === "Escape" && setDraft(null)}>
          <form
            role="dialog"
            aria-modal="true"
            aria-label={draft.id === null ? t("directory.admin.add") : t("directory.admin.edit")}
            className="pb-safe max-h-[92dvh] w-full max-w-md space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-4 shadow-xl md:rounded-2xl"
            onSubmit={(e) => {
              e.preventDefault();
              if (draft.name.trim()) void save();
            }}
          >
            <div className="font-semibold">{draft.id === null ? t("directory.admin.newEntry") : t("directory.admin.editEntry")}</div>
            <div>
              <label className="label" htmlFor="sd-name">
                {t("directory.field.name")}
              </label>
              <input id="sd-name" autoFocus className="input" maxLength={80} required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="sd-company">
                {t("directory.field.company")}
              </label>
              <input id="sd-company" className="input" maxLength={80} value={draft.company} onChange={(e) => setDraft({ ...draft, company: e.target.value })} />
            </div>
            {draft.numbers.map((n, i) => (
              <div key={i} className="flex items-center gap-2">
                <select aria-label={t("directory.admin.labelAria", { n: i + 1 })} className="input w-24 shrink-0" value={n.label} onChange={(e) => setDraft({ ...draft, numbers: draft.numbers.map((x, j) => (j === i ? { ...x, label: e.target.value as NumberLabel } : x)) })}>
                  {LABELS.map((l) => (
                    <option key={l}>{l}</option>
                  ))}
                </select>
                <input aria-label={t("directory.admin.numberAria", { n: i + 1 })} className="input min-w-0 flex-1" type="tel" maxLength={64} value={n.number} onChange={(e) => setDraft({ ...draft, numbers: draft.numbers.map((x, j) => (j === i ? { ...x, number: e.target.value } : x)) })} />
                <button type="button" aria-label={t("directory.admin.removeNumberAria", { n: i + 1 })} className="p-2 text-muted" onClick={() => setDraft({ ...draft, numbers: draft.numbers.filter((_, j) => j !== i) })}>
                  <X size={18} />
                </button>
              </div>
            ))}
            {draft.numbers.length < 10 && (
              <button type="button" className="btn-ghost text-sm" onClick={() => setDraft({ ...draft, numbers: [...draft.numbers, { label: "work", number: "" }] })}>
                {t("directory.admin.addNumber")}
              </button>
            )}
            <div>
              <label className="label" htmlFor="sd-notes">
                {t("directory.field.notes")}
              </label>
              <textarea id="sd-notes" className="input" rows={2} maxLength={1000} value={draft.notes} onChange={(e) => setDraft({ ...draft, notes: e.target.value })} />
            </div>
            {error && <p className="text-sm text-danger">{error}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setDraft(null)}>
                {t("directory.cancel")}
              </button>
              <button type="submit" className="btn-primary">
                {t("directory.save")}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
