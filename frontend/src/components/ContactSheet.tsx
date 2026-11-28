import { Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { LABELS, type ContactInput, type NumberLabel, closeContactSheet, useContacts } from "../lib/contactsStore";
import { useApp } from "../store";
import { effectiveChoice } from "../lib/ringtones";
import RingtonePicker from "./RingtonePicker";
import { type ContactAnswer } from "../lib/alertInfo";
import { useT } from "../lib/i18n";
import { contactAutoAnswer, saveContactAutoAnswer } from "../lib/intercom";

type Row = { label: NumberLabel; number: string };

/** Mount once in App: renders the add/edit sheet whenever `openAddContact()` / Edit asks for it. */
export function ContactSheetHost() {
  const sheet = useContacts((s) => s.sheet);
  if (!sheet) return null;
  const c = sheet.contact;
  return (
    <ContactSheet
      key={c?.id ?? "new"}
      id={c?.id ?? null}
      initial={
        c
          ? { name: c.name, company: c.company, notes: c.notes, ringtone: c.ringtone, preferred_profile_id: c.preferred_profile_id, numbers: c.numbers }
          : {
              name: sheet.prefill?.name ?? "",
              company: "",
              notes: "",
              ringtone: "",
              preferred_profile_id: null,
              numbers: sheet.prefill?.number ? [{ label: "mobile", number: sheet.prefill.number }] : [],
            }
      }
      onClose={closeContactSheet}
    />
  );
}

export default function ContactSheet({ id, initial, onClose }: { id: number | null; initial: ContactInput; onClose: () => void }) {
  const profiles = useApp((s) => s.profiles);
  const save = useContacts((s) => s.save);
  const [name, setName] = useState(initial.name);
  const [company, setCompany] = useState(initial.company);
  const [notes, setNotes] = useState(initial.notes);
  const [ringtone, setRingtone] = useState(initial.ringtone);
  const [pref, setPref] = useState<number | null>(profiles.some((p) => p.id === initial.preferred_profile_id) ? initial.preferred_profile_id : null); // a deleted line's id may be reused
  const [rows, setRows] = useState<Row[]>(initial.numbers.length ? initial.numbers.map((n) => ({ label: n.label, number: n.number })) : [{ label: "mobile", number: "" }]);
  const t = useT();
  const [autoAnswer, setAutoAnswer] = useState<ContactAnswer>(id === null ? "off" : contactAutoAnswer(id));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => ref.current?.focus(), []);

  const setRow = (i: number, p: Partial<Row>) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...p } : x)));

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      await save(id, {
        name: name.trim(),
        company: company.trim(),
        notes: notes.trim(),
        ringtone,
        preferred_profile_id: pref,
        numbers: rows.filter((r) => r.number.trim()).map((r) => ({ label: r.label, number: r.number.trim() })),
      });
      if (id !== null && autoAnswer !== contactAutoAnswer(id)) await saveContactAutoAnswer(id, autoAnswer);
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center"
      onClick={(e) => e.target === e.currentTarget && onClose()}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
        }
      }}
    >
      <form
        role="dialog"
        aria-modal="true"
        aria-label={id === null ? "Add contact" : "Edit contact"}
        className="pb-safe max-h-[92dvh] w-full max-w-md space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-4 shadow-xl md:rounded-2xl"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) void submit();
        }}
      >
        <div className="font-semibold">{id === null ? "New contact" : "Edit contact"}</div>
        <div>
          <label className="label" htmlFor="ct-name">
            Name
          </label>
          <input id="ct-name" ref={ref} className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
        </div>
        <div>
          <label className="label" htmlFor="ct-company">
            Company
          </label>
          <input id="ct-company" className="input" value={company} onChange={(e) => setCompany(e.target.value)} maxLength={80} />
        </div>
        <div className="space-y-2">
          <div className="label">Numbers</div>
          {rows.map((r, i) => (
            <div key={i} className="flex items-center gap-2">
              <select aria-label={`Label for number ${i + 1}`} className="input w-24 shrink-0" value={r.label} onChange={(e) => setRow(i, { label: e.target.value as NumberLabel })}>
                {LABELS.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
              <input
                aria-label={`Number ${i + 1}`}
                className="input min-w-0 flex-1"
                type="tel"
                inputMode="tel"
                value={r.number}
                maxLength={64}
                onChange={(e) => setRow(i, { number: e.target.value })}
              />
              <button type="button" aria-label={`Remove number ${i + 1}`} className="p-2 text-muted" onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>
                <X size={18} />
              </button>
            </div>
          ))}
          {rows.length < 10 && (
            <button type="button" className="btn-ghost text-sm" onClick={() => setRows((x) => [...x, { label: "mobile", number: "" }])}>
              <Plus size={16} className="mr-1 inline" />
              Add number
            </button>
          )}
        </div>
        {profiles.length > 1 && (
          <div>
            <label className="label" htmlFor="ct-line">
              Call with
            </label>
            <select id="ct-line" className="input" value={pref ?? ""} onChange={(e) => setPref(e.target.value ? Number(e.target.value) : null)}>
              <option value="">Current account</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>
        )}
        <details className="rounded-lg border border-border px-3 py-2" open={!!ringtone}>
          <summary className="cursor-pointer text-sm">Ringtone{ringtone ? " (custom)" : ""}</summary>
          <div className="mt-2" role="group" aria-label="Contact ringtone">
            <RingtonePicker value={ringtone} onChange={setRingtone} noneLabel="Default" defaultId={effectiveChoice()} manage={false} />
          </div>
        </details>
        {id !== null && (
          <div>
            <label className="label" htmlFor="ct-autoanswer">
              {t("intercom.contact.autoAnswer")}
            </label>
            <select id="ct-autoanswer" className="input" value={autoAnswer} onChange={(e) => setAutoAnswer(e.target.value as ContactAnswer)}>
              <option value="off">{t("intercom.contact.off")}</option>
              <option value="muted">{t("intercom.contact.muted")}</option>
              <option value="open">{t("intercom.contact.open")}</option>
            </select>
            {autoAnswer === "open" && <p className="mt-1 text-xs text-danger">{t("intercom.contact.openWarning")}</p>}
          </div>
        )}
        <div>
          <label className="label" htmlFor="ct-notes">
            Notes
          </label>
          <textarea id="ct-notes" className="input" rows={3} value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} />
        </div>
        {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
        <div className="flex gap-2">
          <button type="button" className="btn-ghost ml-auto" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={busy || !name.trim()}>
            Save
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
