import { X } from "lucide-react";
import { useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";
import { type Contact, type ContactInput, useContacts } from "../lib/contactsStore";
import { t as tr, useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import { useApp } from "../store";

type Side = "a" | "b";
const toInput = (c: Contact): ContactInput => ({
  name: c.name,
  company: c.company,
  notes: c.notes,
  ringtone: c.ringtone,
  preferred_profile_id: c.preferred_profile_id,
  numbers: c.numbers.map((n) => ({ label: n.label, number: n.number })),
});

/** Union of both contacts' numbers, de-duplicated by digits (non-numeric numbers by text). */
export function unionNumbers(a: Contact, b: Contact) {
  const seen = new Set<string>();
  const out: Contact["numbers"] = [];
  for (const n of [...a.numbers, ...b.numbers]) {
    const k = n.digits || n.number.toLowerCase();
    if (seen.has(k)) continue;
    seen.add(k);
    out.push(n);
  }
  return out;
}

/** Pick a value per field from either contact; numbers are always the union. `a` survives (same id), `b` is removed. */
export default function MergeSheet({ a, b, onClose }: { a: Contact; b: Contact; onClose: () => void }) {
  const t = useT();
  const profiles = useApp((s) => s.profiles);
  const load = useContacts((s) => s.load);
  const [pick, setPick] = useState<Record<string, Side | "both">>({
    name: a.name.length >= b.name.length ? "a" : "b",
    company: a.company ? "a" : "b",
    notes: a.notes && b.notes && a.notes !== b.notes ? "both" : a.notes ? "a" : "b",
    ringtone: a.ringtone ? "a" : "b",
    line: a.preferred_profile_id != null ? "a" : "b",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const numbers = unionNumbers(a, b);
  const lineName = (c: Contact) => profiles.find((p) => p.id === c.preferred_profile_id)?.label ?? t("directory.merge.default");

  const pickOf = (c: Side, field: "name" | "company" | "ringtone") => (c === "a" ? a : b)[field];
  const result = (): ContactInput => {
    const notes = pick.notes === "both" ? [a.notes, b.notes].filter(Boolean).join("\n").slice(0, 1000) : (pick.notes === "a" ? a : b).notes;
    return {
      name: pickOf(pick.name as Side, "name"),
      company: pickOf(pick.company as Side, "company"),
      notes,
      ringtone: pickOf(pick.ringtone as Side, "ringtone"),
      preferred_profile_id: (pick.line === "a" ? a : b).preferred_profile_id,
      numbers: numbers.slice(0, 10).map((x) => ({ label: x.label, number: x.number })),
    };
  };

  const merge = async () => {
    setBusy(true);
    setError("");
    const before = [toInput(a), toInput(b)];
    try {
      const out = await api.post<Contact>("/api/contacts/merge", { keep_id: a.id, remove_id: b.id, merged: result() });
      await load();
      onClose();
      toast(t("directory.merge.merged", { name: out.name }), {
        ms: 8000,
        action: {
          label: t("directory.merge.undo"),
          run: () => {
            void (async () => {
              try {
                await api.put(`/api/contacts/${a.id}`, before[0]);
                await api.post("/api/contacts", before[1]);
              } catch {
                toast(tr("directory.merge.undoFailed"), { tone: "error" });
              }
              await load();
            })();
          },
        },
      });
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const row = (field: string, label: string, va: string, vb: string, both = false) => (
    <fieldset className="space-y-1">
      <legend className="label">{label}</legend>
      {(["a", "b"] as const).map((s) => (
        <label key={s} className="flex items-center gap-2 text-sm">
          <input type="radio" name={`merge-${field}`} checked={pick[field] === s} onChange={() => setPick({ ...pick, [field]: s })} />
          <span className="min-w-0 flex-1 truncate">{(s === "a" ? va : vb) || <span className="text-muted">{t("directory.merge.empty")}</span>}</span>
        </label>
      ))}
      {both && (
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" name={`merge-${field}`} checked={pick[field] === "both"} onChange={() => setPick({ ...pick, [field]: "both" })} />
          {t("directory.merge.both")}
        </label>
      )}
    </fieldset>
  );

  return createPortal(
    <div
      role="presentation"
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center"
      onClick={(e) => e.target === e.currentTarget && onClose()}
      onKeyDown={(e) => e.key === "Escape" && onClose()}
    >
      <div role="dialog" aria-modal="true" aria-label={t("directory.merge.title")} className="pb-safe max-h-[92dvh] w-full max-w-md space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-4 shadow-xl md:rounded-2xl">
        <div className="flex items-center">
          <div className="font-semibold">{t("directory.merge.title")}</div>
          <button aria-label={t("common.close")} className="ms-auto p-1 text-muted" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <p className="text-sm text-muted">
          {t("directory.merge.intro", { a: a.name, b: b.name })}
        </p>
        {row("name", t("directory.field.name"), a.name, b.name)}
        {row("company", t("directory.field.company"), a.company, b.company)}
        {row("notes", t("directory.field.notes"), a.notes, b.notes, !!a.notes && !!b.notes && a.notes !== b.notes)}
        {row("ringtone", t("directory.merge.ringtone"), a.ringtone, b.ringtone)}
        {profiles.length > 1 && row("line", t("directory.merge.line"), lineName(a), lineName(b))}
        <div>
          <div className="label">{t("directory.merge.numbers")}</div>
          <ul className="text-sm">
            {numbers.map((n, i) => (
              <li key={i} className="truncate">
                <span className="text-muted capitalize">{n.label}</span> {n.number}
              </li>
            ))}
          </ul>
        </div>
        {error && <p className="text-sm text-danger">{error}</p>}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>
            {t("directory.cancel")}
          </button>
          <button className="btn-primary" disabled={busy} onClick={() => void merge()}>
            {t("directory.merge.button")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
