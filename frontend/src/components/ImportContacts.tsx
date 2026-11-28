import { Smartphone, X } from "lucide-react";
import { useState } from "react";
import { createPortal } from "react-dom";
import { useContacts } from "../lib/contactsStore";
import { type ImportRow, type ParseResult, contactPickerSupported, importRows, parseContactsFile, pickPhoneContacts, previewRows } from "../lib/vcard";

/** Import sheet: pick a .vcf/.csv (or pick from the phone), review with duplicate badges, import the checked rows. */
export default function ImportContacts({ onClose }: { onClose: () => void }) {
  const [rows, setRows] = useState<ImportRow[] | null>(null);
  const [checked, setChecked] = useState<boolean[]>([]);
  const [parsed, setParsed] = useState<ParseResult | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<number | null>(null);

  const show = (r: ImportRow[]) => {
    setRows(r);
    setChecked(r.map((x) => !x.duplicate)); // duplicates start unchecked
  };

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError("");
    try {
      return await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function onFile(f: File | undefined, map?: Parameters<typeof parseContactsFile>[1]) {
    if (!f) return;
    setFile(f);
    const r = await run(() => parseContactsFile(f, map));
    if (r) {
      setParsed(r);
      show(r.contacts);
    }
  }

  async function fromPhone() {
    const r = await run(async () => previewRows(await pickPhoneContacts()));
    if (r) {
      setParsed(null);
      show(r);
    }
  }

  async function submit() {
    if (!rows) return;
    const n = await run(() => importRows(rows.filter((_, i) => checked[i])));
    if (n !== undefined) {
      setDone(n);
      useContacts.setState({ etag: "" });
      void useContacts.getState().load();
    }
  }

  const sel = checked.filter(Boolean).length;
  const dups = rows?.filter((r) => r.duplicate).length ?? 0;
  const info = parsed?.format === "csv" ? parsed.info : null;
  const col = (key: "name" | "number" | "label", v: string) => {
    const m = { ...info?.mapping, [key]: v === "" ? null : Number(v) };
    void onFile(file ?? undefined, m);
  };

  return createPortal(
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center"
      onClick={(e) => e.target === e.currentTarget && onClose()}
      onKeyDown={(e) => e.key === "Escape" && onClose()}
    >
      <div role="dialog" aria-modal="true" aria-label="Import contacts" className="pb-safe flex max-h-[92dvh] w-full max-w-md flex-col gap-3 overflow-y-auto rounded-t-2xl bg-surface p-4 shadow-xl md:rounded-2xl">
        <div className="flex items-center">
          <div className="font-semibold">Import contacts</div>
          <button aria-label="Close" className="ml-auto p-1 text-muted" onClick={onClose}>
            <X size={20} />
          </button>
        </div>

        {done !== null ? (
          <>
            <p role="status">
              Imported {done} contact{done === 1 ? "" : "s"}.
            </p>
            <button className="btn-primary ml-auto" onClick={onClose}>
              Done
            </button>
          </>
        ) : (
          <>
            {!rows && (
              <>
                <p className="text-sm text-muted">Choose a vCard (.vcf) or CSV file, up to 2 MB.</p>
                <input
                  aria-label="Contact file"
                  type="file"
                  accept=".vcf,.csv,text/vcard,text/x-vcard,text/csv,text/plain"
                  className="input"
                  disabled={busy}
                  onChange={(e) => void onFile(e.target.files?.[0])}
                />
                {contactPickerSupported() && (
                  <button aria-label="Import from phone" className="btn-ghost flex items-center justify-center gap-2" disabled={busy} onClick={() => void fromPhone()}>
                    <Smartphone size={18} /> Import from phone
                  </button>
                )}
              </>
            )}
            {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
            {rows && (
              <>
                {info?.headers && info.headers.length > 0 && (
                  <div className="grid grid-cols-3 gap-2 text-xs">
                    {(["name", "number", "label"] as const).map((k) => (
                      <label key={k} className="space-y-1">
                        <span className="label capitalize">{k} column</span>
                        <select aria-label={`${k} column`} className="input" disabled={busy} value={info.mapping?.[k] ?? ""} onChange={(e) => col(k, e.target.value)}>
                          <option value="">(none)</option>
                          {info.headers!.map((h, i) => (
                            <option key={i} value={i}>
                              {h}
                            </option>
                          ))}
                        </select>
                      </label>
                    ))}
                  </div>
                )}
                <p className="text-sm text-muted">
                  {rows.length} contact{rows.length === 1 ? "" : "s"} found
                  {dups > 0 && `, ${dups} already in contacts`}
                  {parsed && parsed.skipped > 0 && `, ${parsed.skipped} skipped`}.
                </p>
                {rows.length === 0 && <p className="text-sm text-muted">Nothing importable in this file.</p>}
                <ul className="card max-h-[45dvh] divide-y divide-border overflow-y-auto">
                  {rows.map((r, i) => (
                    <li key={i}>
                      <label className="flex cursor-pointer items-center gap-3 px-3 py-2">
                        <input type="checkbox" aria-label={`Select ${r.name}`} checked={checked[i] ?? false} onChange={(e) => setChecked((c) => c.map((v, j) => (j === i ? e.target.checked : v)))} />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium">{r.name}</span>
                          <span className="block truncate text-xs text-muted">{r.numbers.map((n) => n.number).join(", ")}</span>
                        </span>
                        {r.duplicate && <span className="shrink-0 rounded bg-warn/15 px-1.5 py-0.5 text-xs text-warn">already in contacts</span>}
                      </label>
                    </li>
                  ))}
                </ul>
                <div className="flex gap-2">
                  <button className="btn-ghost" onClick={() => setRows(null)}>
                    Back
                  </button>
                  <button aria-label="Import selected" className="btn-primary ml-auto" disabled={busy || sel === 0} onClick={() => void submit()}>
                    Import {sel} selected
                  </button>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
