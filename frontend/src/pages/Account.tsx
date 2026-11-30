import { ChevronLeft, Download, ImagePlus, Trash2, Upload } from "lucide-react";
import { type ChangeEvent, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { apiUrl } from "../lib/base";
import { getLanguagePref, LANGUAGES, saveLocalePrefs, useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import { useApp } from "../store";

type AccountInfo = { username: string; display_name: string; avatar_color: string; avatar_url: string };
type SectionResult = { new: number; duplicate: number; error: string | null };
type ImportResult = { applied: boolean; sections: Record<string, SectionResult> };

const COLORS = ["#3b82f6", "#22c55e", "#f97316", "#a855f7", "#ec4899", "#14b8a6", "#ef4444", "#eab308"];
const AVATAR_MAX = 256 * 1024;
const IMPORT_MAX = 5 * 1024 * 1024;
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];
const SECTION_KEY = {
  account: "account.section.account",
  prefs: "account.section.prefs",
  contacts: "account.section.contacts",
  favorites: "account.section.favorites",
  speed_dials: "account.section.speed_dials",
  feature_buttons: "account.section.feature_buttons",
  screening: "account.section.screening",
  directory: "account.section.directory",
  ui_prefs: "account.section.ui_prefs",
} as const;

async function rawRequest<T>(path: string, body: Blob | string, contentType: string): Promise<T> {
  const res = await fetch(apiUrl(path), { method: "POST", credentials: "same-origin", headers: { "Content-Type": contentType }, body });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : res.statusText);
  return data as T;
}

function Avatar({ info, size = 64 }: { info: AccountInfo; size?: number }) {
  const t = useT();
  const name = info.display_name || info.username;
  if (info.avatar_url)
    return <img src={apiUrl(info.avatar_url)} alt={t("account.avatar.alt")} width={size} height={size} className="shrink-0 rounded-full object-cover" style={{ width: size, height: size }} />;
  return (
    <div
      aria-hidden="true"
      className="flex shrink-0 items-center justify-center rounded-full bg-accent font-semibold text-accent-fg"
      style={{ width: size, height: size, fontSize: size / 2.4, ...(info.avatar_color && { backgroundColor: info.avatar_color, color: "#fff" }) }}
    >
      {name.trim().charAt(0).toUpperCase() || "?"}
    </div>
  );
}

/** Self-service account page (#190) with export / import of everything (#192). Page "account". */
export default function Account() {
  const t = useT();
  const profiles = useApp((s) => s.profiles).filter((p) => p.is_enabled);
  const activeId = useApp((s) => s.activeProfileId);
  const [info, setInfo] = useState<AccountInfo | null>(null);

  /** The browser's active line always follows the choice. Your own lines also become the server-side default (shared
   *  lines can't: the default belongs to the owner). A failed server call keeps the local choice. */
  async function chooseLine(id: number | null) {
    useApp.getState().setActiveProfile(id);
    const p = profiles.find((x) => x.id === id);
    if (!p || p.shared || p.is_default) return;
    try {
      await api.post(`/api/profiles/${p.id}/default`);
      await useApp.getState().loadProfiles();
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [lang, setLang] = useState(getLanguagePref());
  const [preview, setPreview] = useState<{ text: string; result: ImportResult } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const importRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .get<AccountInfo>("/api/account")
      .then((a) => {
        setInfo(a);
        setName(a.display_name);
      })
      .catch((e) => setError((e as Error).message));
  }, []);

  const guard = async (fn: () => Promise<void>) => {
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const saveName = () =>
    guard(async () => {
      setInfo(await api.put<AccountInfo>("/api/account", { display_name: name }));
      toast(t("account.saved"), { tone: "success" });
    });
  const pickColor = (c: string) => guard(async () => setInfo(await api.put<AccountInfo>("/api/account", { avatar_color: c })));

  const upload = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > AVATAR_MAX) return setError(t("account.avatar.tooBig"));
    void guard(async () => setInfo(await rawRequest<AccountInfo>("/api/account/avatar", f, IMAGE_TYPES.includes(f.type) ? f.type : "application/octet-stream")));
  };
  const removeAvatar = () =>
    guard(async () => {
      await api.del("/api/account/avatar");
      setInfo(await api.get<AccountInfo>("/api/account"));
    });

  const chooseFile = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > IMPORT_MAX) return setError(t("account.import.tooBig"));
    void guard(async () => {
      const text = await f.text();
      try {
        setPreview({ text, result: await rawRequest<ImportResult>("/api/account/import", text, "application/json") });
      } catch (err) {
        throw new Error(`${t("account.import.failed")}: ${(err as Error).message}`);
      }
    });
  };
  const applyImport = () =>
    guard(async () => {
      if (!preview) return;
      await rawRequest<ImportResult>("/api/account/import?apply=true", preview.text, "application/json");
      setPreview(null);
      toast(t("account.import.applied"), { tone: "success" });
      await useApp.getState().loadFavorites();
    });

  if (!info) return <div className="p-4 text-muted">{error || "…"}</div>;
  const nothingNew = preview && Object.values(preview.result.sections).every((s) => s.new === 0);

  return (
    <div className="mx-auto w-full max-w-xl space-y-4 p-4 pb-6">
      <div>
        <div className="flex items-center gap-2">
          <button onClick={() => useApp.getState().setPage("settings")} className="-ms-2 p-2 text-muted" aria-label={t("account.back")}>
            <ChevronLeft className="rtl:-scale-x-100" />
          </button>
          <h1 className="text-xl font-semibold">{t("account.title")}</h1>
        </div>
        <p className="mt-1 text-sm text-muted">{t("account.help")}</p>
      </div>

      {error && (
        <p role="alert" className="rounded-xl bg-surface-2 p-3 text-sm text-danger">
          {error}
        </p>
      )}

      <section className="card space-y-3 p-4" aria-labelledby="ac-profile">
        <h2 id="ac-profile" className="font-medium">
          {t("account.profile")}
        </h2>
        <div className="flex items-center gap-3">
          <Avatar info={info} />
          <div className="min-w-0 text-sm text-muted">{t("account.signedInAs", { username: info.username })}</div>
        </div>
        <div>
          <label className="label" htmlFor="ac-name">
            {t("account.displayName")}
          </label>
          <div className="flex gap-2">
            <input id="ac-name" className="input" maxLength={80} value={name} placeholder={t("account.displayName.ph")} onChange={(e) => setName(e.target.value)} />
            <button type="button" className="btn-primary" onClick={() => void saveName()}>
              {t("account.save")}
            </button>
          </div>
        </div>
        <div role="group" aria-label={t("account.avatar")}>
          <div className="label">{t("account.avatar")}</div>
          <div className="flex flex-wrap items-center gap-2">
            {COLORS.map((c) => (
              <button
                key={c}
                type="button"
                aria-label={t("account.avatar.color", { color: c })}
                aria-pressed={info.avatar_color === c}
                onClick={() => void pickColor(c)}
                className={`size-11 rounded-full border-2 ${info.avatar_color === c ? "border-text" : "border-transparent"}`}
                style={{ backgroundColor: c }}
              />
            ))}
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            <input ref={fileRef} type="file" accept={IMAGE_TYPES.join(",")} className="hidden" onChange={upload} aria-label={t("account.avatar.upload")} />
            <button type="button" className="btn-ghost" onClick={() => fileRef.current?.click()}>
              <ImagePlus size={16} aria-hidden="true" /> {t("account.avatar.upload")}
            </button>
            {info.avatar_url && (
              <button type="button" className="btn-ghost text-danger" onClick={() => void removeAvatar()}>
                <Trash2 size={16} aria-hidden="true" /> {t("account.avatar.remove")}
              </button>
            )}
          </div>
          <p className="mt-1 text-xs text-muted">{t("account.avatar.hint")}</p>
        </div>
      </section>

      <section className="card space-y-3 p-4" aria-labelledby="ac-prefs">
        <h2 id="ac-prefs" className="font-medium">
          {t("account.line")}
        </h2>
        <p className="text-sm text-muted">{t("account.line.help")}</p>
        {profiles.length === 0 ? (
          <p className="text-sm text-muted">{t("account.line.none")}</p>
        ) : (
          <select className="input" aria-label={t("account.line")} value={activeId ?? ""} onChange={(e) => void chooseLine(Number(e.target.value) || null)}>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        )}
        <div>
          <label className="label" htmlFor="ac-lang">
            {t("account.language")}
          </label>
          <select
            id="ac-lang"
            className="input"
            value={lang}
            onChange={(e) => {
              setLang(e.target.value);
              void guard(() => saveLocalePrefs({ language: e.target.value }));
            }}
          >
            <option value="">{t("account.language.auto")}</option>
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>
                {l.name}
              </option>
            ))}
          </select>
        </div>
      </section>

      <section className="card p-4" aria-labelledby="ac-sec">
        <h2 id="ac-sec" className="mb-2 font-medium">
          {t("account.security")}
        </h2>
        <div className="flex flex-col gap-2">
          <button type="button" className="btn-ghost justify-start" onClick={() => useApp.getState().setPage("settings")}>
            {t("account.security.twofa")}
          </button>
          <button type="button" className="btn-ghost justify-start" onClick={() => useApp.getState().setPage("settings")}>
            {t("account.security.devices")}
          </button>
        </div>
      </section>

      <section className="card space-y-3 p-4" aria-labelledby="ac-data">
        <h2 id="ac-data" className="font-medium">
          {t("account.data")}
        </h2>
        <p className="text-sm text-muted">{t("account.data.help")}</p>
        <div className="flex flex-wrap gap-2">
          <a className="btn-ghost" href={apiUrl("/api/account/export")} download="dialdeck-export.json">
            <Download size={16} aria-hidden="true" /> {t("account.export")}
          </a>
          <input ref={importRef} type="file" accept="application/json,.json" className="hidden" onChange={chooseFile} aria-label={t("account.import")} />
          <button type="button" className="btn-ghost" onClick={() => importRef.current?.click()}>
            <Upload size={16} aria-hidden="true" /> {t("account.import")}
          </button>
        </div>
        <p className="text-xs text-muted">{t("account.export.note")}</p>
        {preview && (
          <div className="space-y-2 rounded-xl bg-surface-2 p-3" role="region" aria-label={t("account.import.preview")}>
            <h3 className="text-sm font-medium">{t("account.import.preview")}</h3>
            <ul className="space-y-1 text-sm">
              {Object.entries(preview.result.sections).map(([k, s]) => {
                const label = k in SECTION_KEY ? t(SECTION_KEY[k as keyof typeof SECTION_KEY]) : k;
                return (
                  <li key={k} className={s.error ? "text-danger" : undefined}>
                    {s.error ? t("account.import.skipped", { name: label, error: s.error }) : t("account.import.row", { name: label, new: s.new, dup: s.duplicate })}
                  </li>
                );
              })}
            </ul>
            {nothingNew && <p className="text-sm text-muted">{t("account.import.nothing")}</p>}
            <div className="flex gap-2">
              <button type="button" className="btn-primary" disabled={!!nothingNew} onClick={() => void applyImport()}>
                {t("account.import.apply")}
              </button>
              <button type="button" className="btn-ghost" onClick={() => setPreview(null)}>
                {t("account.import.cancel")}
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
