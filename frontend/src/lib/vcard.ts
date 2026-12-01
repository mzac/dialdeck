// Contact import/export helpers. Parsing (vCard 2.1/3.0/4.0, CSV) happens on the server, which is more robust than
// a client parser and keeps one set of limits; this file wraps the endpoints and the Android Contact Picker.
import { emitAuthLost } from "./events";
import type { NumberLabel } from "./contactsStore";
import { apiUrl } from "./base";
import { t } from "./i18n";

export type ImportNumber = { label: NumberLabel | string; number: string };
export type ImportRow = { name: string; company: string; notes: string; numbers: ImportNumber[]; duplicate?: boolean };
export type CsvMapping = { name: number | null; number: number | null; label: number | null };
export type ParseResult = {
  format: "vcard" | "csv";
  skipped: number;
  info: { headers?: string[]; mapping?: CsvMapping };
  contacts: ImportRow[];
};

export const MAX_FILE_BYTES = 2 * 1024 * 1024;
export const IMPORT_BATCH = 1000;

async function fail(res: Response): Promise<never> {
  if (res.status === 401) emitAuthLost();
  let msg = `Request failed (${res.status})`;
  try {
    const j = await res.json();
    if (typeof j.detail === "string") msg = j.detail;
  } catch {
    /* keep default */
  }
  throw new Error(msg);
}

/** Upload a .vcf/.csv for parsing; nothing is stored. Rows come back with a `duplicate` flag. */
export async function parseContactsFile(file: Blob, map?: Partial<Record<"name" | "number" | "label", number | null>>): Promise<ParseResult> {
  if (file.size > MAX_FILE_BYTES) throw new Error(t("shell.file.larger2mb"));
  const q = new URLSearchParams();
  if (map?.name != null) q.set("name_col", String(map.name));
  if (map?.number != null) q.set("number_col", String(map.number));
  if (map?.label != null) q.set("label_col", String(map.label));
  const res = await fetch(apiUrl(`/api/contacts/parse?${q}`), { method: "POST", credentials: "same-origin", body: file });
  if (!res.ok) return fail(res);
  return res.json();
}

/** Same duplicate check for rows that were not parsed server-side (Contact Picker). */
export async function previewRows(rows: ImportRow[]): Promise<ImportRow[]> {
  const res = await fetch(apiUrl("/api/contacts/import"), {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ contacts: rows.slice(0, IMPORT_BATCH), dry_run: true }),
  });
  if (!res.ok) return fail(res);
  return (await res.json()).contacts;
}

/** Create the chosen rows, in batches of 1000. Returns how many were created. */
export async function importRows(rows: ImportRow[]): Promise<number> {
  let created = 0;
  for (let i = 0; i < rows.length; i += IMPORT_BATCH) {
    const res = await fetch(apiUrl("/api/contacts/import"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ contacts: rows.slice(i, i + IMPORT_BATCH).map(({ name, company, notes, numbers }) => ({ name, company, notes, numbers })) }),
    });
    if (!res.ok) return fail(res);
    created += (await res.json()).created;
  }
  return created;
}

/** Download an export (the endpoint sets Content-Disposition; fetching first lets us surface errors). */
export async function downloadExport(kind: "vcf" | "csv"): Promise<void> {
  const res = await fetch(apiUrl(`/api/contacts/export.${kind}`), { credentials: "same-origin" });
  if (!res.ok) return fail(res);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `dialdeck-contacts.${kind}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

type PickerContact = { name?: string[]; tel?: string[] };
type ContactsManager = { select: (props: string[], opts?: { multiple?: boolean }) => Promise<PickerContact[]> };

/** Android Chrome's Contact Picker is the only place this exists; everywhere else the button is hidden. */
export const contactPickerSupported = () => typeof navigator !== "undefined" && "contacts" in navigator && typeof window !== "undefined" && "ContactsManager" in window;

export async function pickPhoneContacts(): Promise<ImportRow[]> {
  const picked = await (navigator as unknown as { contacts: ContactsManager }).contacts.select(["name", "tel"], { multiple: true });
  return picked
    .filter((p) => p.tel?.length)
    .map((p) => ({ name: p.name?.[0] ?? p.tel![0], company: "", notes: "", numbers: p.tel!.map((number) => ({ label: "mobile", number })) }));
}
