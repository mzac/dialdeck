import { BookUser, Download, GitMerge, Phone, Plus, Upload } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import Avatar from "../components/Avatar";
import AzScrubber from "../components/AzScrubber";
import EmptyState from "../components/EmptyState";
import PullToRefresh from "../components/PullToRefresh";
import { SkeletonList } from "../components/Skeleton";
import ContactDetail from "../components/ContactDetail";
import ImportContacts from "../components/ImportContacts";
import MergeSheet from "../components/MergeSheet";
import { findDuplicates } from "../lib/contacts";
import { downloadExport } from "../lib/vcard";
import { type Contact, openAddContact, useContacts } from "../lib/contactsStore";
import { badgeLabel } from "../lib/badgeLabel";
import { useT } from "../lib/i18n";
import { phone, usePhone } from "../phone/engine";

const CHUNK = 200;
const RAIL_MIN = 30; // the A-Z rail only earns its space on longer lists
const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });
/** First letter without accents ("Élodie" -> "E"); anything that is not a letter files under "#". */
const letterOf = (name: string) => {
  const c = Array.from(name.trim().normalize("NFD"))[0]?.toUpperCase() ?? "#";
  return /\p{L}/u.test(c) ? c : "#";
};

const matcher = (q: string) => {
  const needle = q.trim().toLowerCase();
  const digits = needle.replace(/\D/g, "");
  return (c: Contact) =>
    !needle ||
    c.name.toLowerCase().includes(needle) ||
    c.company.toLowerCase().includes(needle) ||
    c.numbers.some((n) => n.number.toLowerCase().includes(needle) || (digits.length > 1 && n.digits.includes(digits)));
};

export default function Contacts() {
  const t = useT();
  const { contacts, loaded, load } = useContacts();
  const sourceContacts = useContacts((s) => s.sourceContacts);
  const reg = usePhone((s) => s.reg);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<{ id: number; source?: string } | null>(null);
  const [importing, setImporting] = useState(false);
  const [merging, setMerging] = useState<[Contact, Contact] | null>(null);
  const [exportErr, setExportErr] = useState("");
  const [limit, setLimit] = useState(CHUNK); // render in chunks: thousands of rows are slow

  useEffect(() => {
    void load();
  }, [load]);

  const groups = useMemo(() => {
    const by = new Map<string, Contact[]>();
    for (const c of contacts.filter(matcher(q)).sort((a, b) => collator.compare(a.name, b.name))) {
      const l = letterOf(c.name);
      by.set(l, [...(by.get(l) ?? []), c]);
    }
    // "#" last
    return [...by.entries()].sort(([a], [b]) => (a === "#" ? 1 : b === "#" ? -1 : collator.compare(a, b)));
  }, [contacts, q]);
  const dups = useMemo(() => findDuplicates(contacts), [contacts]);
  const srcGroups = useMemo(
    () =>
      sourceContacts
        .map((s) => ({ ...s, contacts: s.contacts.filter(matcher(q)).sort((a, b) => collator.compare(a.name, b.name)) }))
        .filter((s) => s.contacts.length > 0),
    [sourceContacts, q],
  );
  useEffect(() => setLimit(CHUNK), [q]);
  const shown = useMemo(() => {
    let left = limit;
    const out: [string, Contact[]][] = [];
    for (const [l, list] of groups) {
      if (left <= 0) break;
      out.push([l, list.slice(0, left)]);
      left -= list.length;
    }
    return out;
  }, [groups, limit]);
  const total = useMemo(() => groups.reduce((n, [, l]) => n + l.length, 0), [groups]);

  const jump = useCallback((letter: string) => {
    setLimit(Number.MAX_SAFE_INTEGER); // the section may be past the rendered chunk
    requestAnimationFrame(() => document.getElementById(`az-${letter}`)?.scrollIntoView({ block: "start" }));
  }, []);

  const opened = open
    ? open.source
      ? sourceContacts.find((s) => s.id === open.source)?.contacts.find((c) => c.id === open.id)
      : contacts.find((c) => c.id === open.id)
    : undefined;
  if (opened) return <ContactDetail contact={opened} onBack={() => setOpen(null)} />;

  return (
    <PullToRefresh onRefresh={load}>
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
        <button aria-label="Import contacts" className="btn-ghost shrink-0 p-2.5" onClick={() => setImporting(true)}>
          <Upload size={20} />
        </button>
        <button
          aria-label="Export contacts"
          className="btn-ghost shrink-0 p-2.5"
          disabled={contacts.length === 0}
          onClick={() => {
            setExportErr("");
            downloadExport("vcf").catch((e) => setExportErr((e as Error).message));
          }}
        >
          <Download size={20} />
        </button>
        <button aria-label="Add contact" className="btn-primary shrink-0 p-2.5" onClick={() => openAddContact()}>
          <Plus size={20} />
        </button>
      </div>
      {importing && <ImportContacts onClose={() => setImporting(false)} />}
      {merging && <MergeSheet a={merging[0]} b={merging[1]} onClose={() => setMerging(null)} />}
      {exportErr && <p className="mb-2 text-sm text-danger">{exportErr}</p>}
      {dups.length > 0 && !q && (
        <div className="card mb-3 flex items-center gap-2 p-2.5 text-sm">
          <GitMerge size={18} className="shrink-0 text-muted" />
          <span className="min-w-0 flex-1 truncate">
            {t("directory.dup.share", { a: dups[0][0].name, b: dups[0][1].name })}
            {dups.length > 1 ? ` ${t("directory.dup.more", { n: dups.length - 1 })}` : ""}
          </span>
          <button className="btn-ghost shrink-0" onClick={() => setMerging(dups[0])}>
            {t("directory.merge.button")}
          </button>
        </div>
      )}
      {contacts.length > 0 && (
        <p className="mb-2 text-right text-xs text-muted">
          <button className="underline" onClick={() => downloadExport("csv").catch((e) => setExportErr((e as Error).message))}>
            Export as CSV
          </button>
        </p>
      )}
      {!loaded && <SkeletonList />}
      {loaded && contacts.length === 0 && srcGroups.length === 0 && (
        <EmptyState
          icon={<BookUser size={32} />}
          title={t("motion.empty.contacts")}
          hint={t("motion.empty.contactsHint")}
          action={{ label: t("motion.empty.contactsAction"), onClick: () => setImporting(true) }}
        />
      )}
      {contacts.length > 0 && groups.length === 0 && srcGroups.length === 0 && <p className="py-8 text-center text-muted">No matches.</p>}
      {shown.map(([letter, list]) => (
        <section key={letter} id={`az-${letter}`} aria-label={t("directory.az.section", { letter })} className="scroll-mt-1">
          <h2 className="sticky top-0 z-10 bg-bg/95 px-1 py-1 text-xs font-semibold text-muted backdrop-blur">{letter}</h2>
          <ul className="card mb-3 divide-y divide-border overflow-hidden">
            {list.map((c) => (
              <li key={c.id}>
                <button className="flex w-full items-center gap-3 px-3 py-2.5 text-left" onClick={() => setOpen({ id: c.id })}>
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
      {total > limit && (
        <button className="btn-ghost w-full" onClick={() => setLimit((n) => n + CHUNK)}>
          Show more ({total - limit} more)
        </button>
      )}
      {srcGroups.map((s) => (
        <section key={s.id} aria-label={s.id === "users" ? t("directory.users") : t("directory.source", { badge: badgeLabel(s.badge) })} className="mt-4">
          <h2 className="px-1 py-1 text-xs font-semibold text-muted uppercase">{s.id === "users" ? t("directory.users") : t("directory.source", { badge: badgeLabel(s.badge) })}</h2>
          <ul className="card mb-3 divide-y divide-border overflow-hidden">
            {s.contacts.map((c) => (
              <li key={c.id} className="flex items-center">
                <button className="flex min-w-0 flex-1 items-center gap-3 px-3 py-2.5 text-left" onClick={() => setOpen({ id: c.id, source: s.id })}>
                  <Avatar name={c.name} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{c.name}</span>
                    <span className="block truncate text-xs text-muted">
                      {badgeLabel(c.badge ?? s.badge)} · {c.company || c.numbers[0]?.number || ""}
                    </span>
                  </span>
                </button>
                {s.id === "users" && c.numbers[0] && (
                  <button
                    aria-label={t("directory.callUser", { name: c.name, number: c.numbers[0].number })}
                    disabled={reg !== "registered"}
                    className="mr-2 rounded-full bg-ok/15 p-2.5 text-ok disabled:opacity-40"
                    onClick={() => void phone.dialConfirm(c.numbers[0].number)}
                  >
                    <Phone size={20} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
      {contacts.length >= RAIL_MIN && groups.length > 1 && <AzScrubber letters={groups.map(([l]) => l)} onJump={jump} />}
    </div>
    </PullToRefresh>
  );
}
