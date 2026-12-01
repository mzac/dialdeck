import { Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { LABELS, type ContactInput, type NumberLabel, closeContactSheet, useContacts } from "../lib/contactsStore";
import { useApp } from "../store";
import { effectiveChoice } from "../lib/ringtones";
import { numberLabel } from "./contactLabel";
import RingtonePicker from "./RingtonePicker";
import Sheet from "./Sheet";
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

  return (
    <Sheet
      label={id === null ? t("contacts.sheet.add") : t("contacts.sheet.edit")}
      onClose={onClose}
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) void submit();
      }}
    >
        <div className="font-semibold">{id === null ? t("contacts.sheet.new") : t("contacts.sheet.edit")}</div>
        <div>
          <label className="label" htmlFor="ct-name">
            {t("contacts.sheet.name")}
          </label>
          <input id="ct-name" ref={ref} className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
        </div>
        <div>
          <label className="label" htmlFor="ct-company">
            {t("contacts.sheet.company")}
          </label>
          <input id="ct-company" className="input" value={company} onChange={(e) => setCompany(e.target.value)} maxLength={80} />
        </div>
        <div className="space-y-2">
          <div className="label">{t("contacts.sheet.numbers")}</div>
          {rows.map((r, i) => (
            <div key={i} className="flex items-center gap-2">
              <select aria-label={t("contacts.sheet.labelFor", { n: i + 1 })} className="input w-24 shrink-0" value={r.label} onChange={(e) => setRow(i, { label: e.target.value as NumberLabel })}>
                {LABELS.map((l) => (
                  <option key={l} value={l}>
                    {numberLabel(l)}
                  </option>
                ))}
              </select>
              <input
                aria-label={t("contacts.sheet.numberN", { n: i + 1 })}
                className="input min-w-0 flex-1"
                type="tel"
                dir="ltr"
                inputMode="tel"
                value={r.number}
                maxLength={64}
                onChange={(e) => setRow(i, { number: e.target.value })}
              />
              <button type="button" aria-label={t("contacts.sheet.removeN", { n: i + 1 })} className="p-2 text-muted" onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>
                <X size={18} />
              </button>
            </div>
          ))}
          {rows.length < 10 && (
            <button type="button" className="btn-ghost text-sm" onClick={() => setRows((x) => [...x, { label: "mobile", number: "" }])}>
              <Plus size={16} className="me-1 inline" />
              {t("contacts.sheet.addNumber")}
            </button>
          )}
        </div>
        {profiles.length > 1 && (
          <div>
            <label className="label" htmlFor="ct-line">
              {t("contacts.sheet.callWith")}
            </label>
            <select id="ct-line" className="input" value={pref ?? ""} onChange={(e) => setPref(e.target.value ? Number(e.target.value) : null)}>
              <option value="">{t("contacts.sheet.currentAccount")}</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>
        )}
        <details className="rounded-lg border border-border px-3 py-2" open={!!ringtone}>
          <summary className="cursor-pointer text-sm">{ringtone ? t("contacts.sheet.ringtoneCustom") : t("contacts.sheet.ringtone")}</summary>
          <div className="mt-2" role="group" aria-label={t("contacts.sheet.ringtoneGroup")}>
            <RingtonePicker value={ringtone} onChange={setRingtone} noneLabel={t("contacts.sheet.default")} defaultId={effectiveChoice()} manage={false} />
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
            {t("contacts.sheet.notes")}
          </label>
          <textarea id="ct-notes" className="input" rows={3} value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} />
        </div>
        {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
        <div className="flex gap-2">
          <button type="button" className="btn-ghost ms-auto" onClick={onClose}>
            {t("contacts.sheet.cancel")}
          </button>
          <button type="submit" className="btn-primary" disabled={busy || !name.trim()}>
            {t("contacts.sheet.save")}
          </button>
        </div>
    </Sheet>
  );
}
