import { UserPlus, X } from "lucide-react";
import { openAddContact, useContacts } from "../lib/contactsStore";
import { matchContact } from "../lib/contacts";
import { useT } from "../lib/i18n";

/** #65: the contact behind the call (numbers, notes), or `Add to contacts` when the number is unknown. */
export default function InCallContactCard({ number, name, onClose }: { number: string; name: string; onClose: () => void }) {
  const t = useT();
  const contacts = useContacts((s) => s.contacts);
  const hit = matchContact(number, contacts) ?? matchContact(number);
  const contact = hit?.contact;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50">
      <button aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("incall.contactCard")}
        className="relative max-h-[80%] w-full max-w-md overflow-y-auto rounded-t-2xl bg-surface p-5 pb-8 text-text"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate text-xl font-medium">{contact?.name || name || number}</div>
            {contact?.company && <div className="truncate text-sm text-muted">{contact.company}</div>}
            {!contact && <div className="text-sm text-muted">{t("incall.contactUnknown")}</div>}
          </div>
          <button aria-label={t("incall.contactClose")} className="p-2 text-muted" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <div className="mt-4">
          <div className="label">{t("incall.contactNumbers")}</div>
          <ul className="space-y-1">
            {(contact?.numbers.length ? contact.numbers : [{ label: "other", number, digits: "" }]).map((n) => (
              <li key={n.number} className="flex items-baseline justify-between gap-3 rounded-lg bg-surface-2 px-3 py-2">
                <span dir="ltr" className="truncate">
                  {n.number}
                </span>
                <span className="text-xs text-muted">{n.label}</span>
              </li>
            ))}
          </ul>
        </div>
        {contact?.notes && (
          <div className="mt-4">
            <div className="label">{t("incall.contactNotes")}</div>
            <p className="whitespace-pre-wrap text-sm">{contact.notes}</p>
          </div>
        )}
        {!contact && (
          <button
            className="btn-primary mt-5 w-full"
            onClick={() => {
              onClose();
              openAddContact({ number, name });
            }}
          >
            <UserPlus size={18} /> {t("incall.addToContacts")}
          </button>
        )}
      </div>
    </div>
  );
}
