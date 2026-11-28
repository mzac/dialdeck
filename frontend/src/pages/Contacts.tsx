import { Plus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import Avatar from "../components/Avatar";
import ContactDetail from "../components/ContactDetail";
import { type Contact, openAddContact, useContacts } from "../lib/contactsStore";

const letterOf = (name: string) => {
  const c = Array.from(name.trim())[0]?.toUpperCase() ?? "#";
  return /\p{L}/u.test(c) ? c : "#";
};

export default function Contacts() {
  const { contacts, loaded, load } = useContacts();
  const [q, setQ] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);

  useEffect(() => {
    void load();
  }, [load]);

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const digits = needle.replace(/\D/g, "");
    const hit = (c: Contact) =>
      !needle ||
      c.name.toLowerCase().includes(needle) ||
      c.company.toLowerCase().includes(needle) ||
      c.numbers.some((n) => n.number.toLowerCase().includes(needle) || (digits.length > 1 && n.digits.includes(digits)));
    const by = new Map<string, Contact[]>();
    for (const c of contacts.filter(hit).sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }))) {
      const l = letterOf(c.name);
      by.set(l, [...(by.get(l) ?? []), c]);
    }
    // "#" last
    return [...by.entries()].sort(([a], [b]) => (a === "#" ? 1 : b === "#" ? -1 : a.localeCompare(b)));
  }, [contacts, q]);

  const open = contacts.find((c) => c.id === openId);
  if (open) return <ContactDetail contact={open} onBack={() => setOpenId(null)} />;

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex items-center gap-2">
        <input
          aria-label="Search contacts"
          type="search"
          className="input min-w-0 flex-1"
          placeholder="Search contacts"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button aria-label="Add contact" className="btn-primary shrink-0 p-2.5" onClick={() => openAddContact()}>
          <Plus size={20} />
        </button>
      </div>
      {loaded && contacts.length === 0 && <p className="py-8 text-center text-muted">No contacts yet. Tap + to add one.</p>}
      {contacts.length > 0 && groups.length === 0 && <p className="py-8 text-center text-muted">No matches.</p>}
      {groups.map(([letter, list]) => (
        <section key={letter} aria-label={`Contacts ${letter}`}>
          <h2 className="sticky top-0 z-10 bg-bg/95 px-1 py-1 text-xs font-semibold text-muted backdrop-blur">{letter}</h2>
          <ul className="card mb-3 divide-y divide-border overflow-hidden">
            {list.map((c) => (
              <li key={c.id}>
                <button className="flex w-full items-center gap-3 px-3 py-2.5 text-left" onClick={() => setOpenId(c.id)}>
                  <Avatar name={c.name} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{c.name}</span>
                    <span className="block truncate text-xs text-muted">{c.company || c.numbers[0]?.number || ""}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
