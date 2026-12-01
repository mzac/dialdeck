import { blockNumber } from "../lib/screening";
import { ArrowLeft, Copy, GitMerge, ShieldOff, Pencil, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { contactHasNumber, findDuplicates } from "../lib/contacts";
import { toast } from "../lib/toast";
import MergeSheet from "./MergeSheet";
import { badgeLabel } from "../lib/badgeLabel";
import { formatLocale, useT } from "../lib/i18n";
import { type Contact, openEditContact, useContacts } from "../lib/contactsStore";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import Avatar from "./Avatar";
import { numberLabel } from "./contactLabel";
import Ltr from "./Ltr";
import { FavoriteStar } from "./FavoritesStrip";

type Call = { id: number; direction: "in" | "out"; remote_number: string; started_at: number; seconds: number; disposition: string | null };

export default function ContactDetail({ contact, onBack }: { contact: Contact; onBack: () => void }) {
  const t = useT();
  const reg = usePhone((s) => s.reg);
  const profiles = useApp((s) => s.profiles);
  const remove = useContacts((s) => s.remove);
  const openCallDetail = useApp((s) => s.openCallDetail);
  const [calls, setCalls] = useState<Call[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  const [merging, setMerging] = useState<[Contact, Contact] | null>(null);
  const ro = !!contact.readOnly; // household / user-directory / CardDAV entries: no edit, delete or merge
  const personal = useContacts((s) => s.contacts);
  const save = useContacts((s) => s.save);
  const dup = ro ? undefined : findDuplicates(personal).find(([a, b]) => a.id === contact.id || b.id === contact.id);

  const copy = async () => {
    try {
      await save(null, {
        name: contact.name,
        company: contact.company,
        notes: contact.notes,
        ringtone: "",
        preferred_profile_id: null,
        numbers: contact.numbers.map((n) => ({ label: n.label, number: n.number })),
      });
      toast(t("directory.detail.copied", { name: contact.name }), { tone: "success" });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  useEffect(() => {
    if (ro) return;
    let live = true;
    api
      .get<Call[]>("/api/history?limit=100")
      .then((all) => live && setCalls(all.filter((c) => contactHasNumber(contact, c.remote_number)).slice(0, 10)))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [contact, ro]);

  const line = profiles.find((p) => p.id === contact.preferred_profile_id);
  const call = (number: string) => {
    void phone.dialConfirm(number, line?.id);
  };

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex items-center">
        <button aria-label={t("contacts.detail.back")} className="-ms-2 p-2 text-muted" onClick={onBack}>
          <ArrowLeft size={22} className="rtl:-scale-x-100" />
        </button>
        <div className="ms-auto flex gap-1">
          {ro ? (
            <button aria-label={t("directory.detail.copy")} className="btn-ghost flex items-center gap-1 text-sm" onClick={() => void copy()}>
              <Copy size={18} /> {t("directory.detail.copy")}
            </button>
          ) : (
            <>
              <button aria-label={t("contacts.detail.edit")} className="p-2 text-muted" onClick={() => openEditContact(contact)}>
                <Pencil size={20} />
              </button>
              <button aria-label={t("contacts.detail.delete")} className="p-2 text-danger" onClick={() => setConfirming(true)}>
                <Trash2 size={20} />
              </button>
            </>
          )}
        </div>
      </div>

      <div className="mb-5 flex flex-col items-center gap-2 text-center">
        <Avatar name={contact.name} size={80} />
        <h1 className="text-xl font-semibold">{contact.name}</h1>
        {contact.company && <div className="text-sm text-muted">{contact.company}</div>}
        {ro && <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">{badgeLabel(contact.badge ?? "")}</span>}
        {dup && (
          <button className="btn-ghost flex items-center gap-1 text-sm" onClick={() => setMerging(dup)}>
            <GitMerge size={16} /> {t("directory.detail.mergeWith", { name: dup[0].id === contact.id ? dup[1].name : dup[0].name })}
          </button>
        )}
        {merging && <MergeSheet a={merging[0]} b={merging[1]} onClose={() => (setMerging(null), onBack())} />}
        {line && <div className="text-xs text-muted">{t("contacts.detail.line", { line: line.label })}</div>}
      </div>

      {confirming && (
        <div role="alertdialog" aria-label={t("contacts.detail.confirm")} className="card mb-4 flex items-center gap-2 p-3 text-sm">
          <span className="flex-1">{t("contacts.detail.confirmText", { name: contact.name })}</span>
          <button className="btn-ghost" onClick={() => setConfirming(false)}>
            {t("contacts.detail.cancel")}
          </button>
          <button
            className="btn-danger"
            onClick={() =>
              remove(contact.id)
                .then(onBack)
                .catch((e) => setError((e as Error).message))
            }
          >
            {t("contacts.detail.deleteYes")}
          </button>
        </div>
      )}
      {error && <p className="mb-3 text-sm text-danger">{error}</p>}

      {contact.numbers.length === 0 && <p className="py-4 text-center text-muted">{t("contacts.detail.noNumbers")}</p>}
      <ul className="card mb-4 divide-y divide-border overflow-hidden">
        {contact.numbers.map((n, i) => (
          <li key={i} className="flex items-center gap-1 px-3 py-2">
            <div className="min-w-0 flex-1">
              <div className="text-xs text-muted capitalize">{numberLabel(n.label)}</div>
              <Ltr as="div" className="truncate">{n.number}</Ltr>
            </div>
            <FavoriteStar number={n.number} name={contact.name} who={`${contact.name} ${n.number}`} />
            {!ro && (
              <button aria-label={t("contacts.detail.blockAria", { number: n.number })} title={t("directory.detail.block")} className="p-2 text-muted" onClick={() => void blockNumber(n.number, contact.name)}>
                <ShieldOff size={18} />
              </button>
            )}
            <button
              aria-label={t("contacts.detail.callAria", { label: numberLabel(n.label), number: n.number })}
              disabled={reg !== "registered"}
              className="rounded-full bg-ok/15 p-2.5 text-ok disabled:opacity-40"
              onClick={() => call(n.number)}
            >
              <Phone size={20} />
            </button>
          </li>
        ))}
      </ul>

      {contact.notes && (
        <div className="card mb-4 p-3">
          <div className="text-xs text-muted">{t("contacts.detail.notes")}</div>
          <p className="text-sm whitespace-pre-wrap">{contact.notes}</p>
        </div>
      )}

      {calls.length > 0 && (
        <>
          <div className="mb-1 flex items-center justify-between">
            <h2 className="text-xs font-medium text-muted uppercase">{t("contacts.detail.recent")}</h2>
            <button className="text-xs text-accent" onClick={() => openCallDetail(calls[0]!.remote_number, contact.name)}>
              {t("history.contact.viewAll")}
            </button>
          </div>
          <ul className="card divide-y divide-border overflow-hidden text-sm">
            {calls.map((c) => {
              const Icon = c.disposition === "missed" ? PhoneMissed : c.direction === "in" ? PhoneIncoming : PhoneOutgoing;
              return (
                <li key={c.id} className="flex items-center gap-2 px-3 py-2">
                  <Icon size={16} className={c.disposition === "missed" ? "text-danger" : "text-muted"} />
                  <Ltr className="flex-1 truncate">{c.remote_number}</Ltr>
                  <span className="text-muted">{new Date(c.started_at).toLocaleString(formatLocale(), { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
