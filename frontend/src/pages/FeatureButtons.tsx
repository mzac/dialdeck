import { ChevronLeft, Pencil, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import ForwardingGuide from "../components/ForwardingGuide";
import { KIND_KEY, WHERE_KEY, useFeatures } from "../lib/features";
import {
  type FeatureButton,
  type FeatureKind,
  type FeatureWhere,
  KINDS,
  MAX_BUTTONS,
  PRESETS,
  normalizeTemplate,
  validTemplate,
} from "../lib/featurePresets";
import { useContacts } from "../lib/contactsStore";
import { useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import { useApp } from "../store";

type Form = { id: number | null; label: string; kind: FeatureKind; template: string; where: FeatureWhere; profile: string; contact: string };
const BLANK: Form = { id: null, label: "", kind: "dial", template: "", where: "both", profile: "", contact: "" };
const WHERES: FeatureWhere[] = ["both", "phone", "incall"];

/** Manage the feature-code buttons (park, pickup, DND, PINs...) and the call-forwarding guide. Page "features". */
export default function FeatureButtons() {
  const t = useT();
  const { buttons, loaded } = useFeatures();
  const profiles = useApp((s) => s.profiles);
  const contacts = useContacts((s) => s.contacts).filter((c) => !c.source);
  const [form, setForm] = useState<Form>(BLANK);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    void useFeatures.getState().load().catch((e) => setError((e as Error).message));
    void useContacts.getState().load().catch(() => {});
  }, []);

  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm((f) => ({ ...f, [k]: v }));
  const edit = (b: FeatureButton) =>
    setForm({
      id: b.id,
      label: b.label,
      kind: b.kind,
      template: b.template,
      where: b.where,
      profile: b.profile_id === null ? "" : String(b.profile_id),
      contact: b.contact_id === null ? "" : String(b.contact_id),
    });
  const templateOk = !form.template || validTemplate(form.template);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!form.label.trim() || !validTemplate(form.template)) return;
    setBusy(true);
    setError("");
    const body = {
      label: form.label,
      kind: form.kind,
      template: normalizeTemplate(form.template),
      where: form.where,
      profile_id: form.profile ? Number(form.profile) : null,
      contact_id: form.contact ? Number(form.contact) : null,
    };
    try {
      if (form.id === null) await useFeatures.getState().add(body);
      else await useFeatures.getState().edit(form.id, body);
      setForm(BLANK);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(b: FeatureButton) {
    try {
      await useFeatures.getState().remove(b.id);
      if (form.id === b.id) setForm(BLANK);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function addPreset(id: string) {
    const p = PRESETS.find((x) => x.id === id);
    if (!p) return;
    if (buttons.length + p.buttons.length > MAX_BUTTONS) {
      toast(t("features.presets.cap", { max: MAX_BUTTONS }), { tone: "warn" });
      return;
    }
    try {
      for (const b of p.buttons) await useFeatures.getState().add(b);
      toast(t("features.presets.added", { n: p.buttons.length }), { tone: "success" });
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="mx-auto w-full max-w-xl space-y-4 p-4 pb-6">
      <div>
        <div className="flex items-center gap-2">
          <button onClick={() => useApp.getState().setPage("settings")} className="-ms-2 p-2 text-muted" aria-label="Back">
            <ChevronLeft className="rtl:-scale-x-100" />
          </button>
          <h1 className="text-xl font-semibold">{t("features.page.title")}</h1>
        </div>
        <p className="mt-1 text-sm text-muted">{t("features.page.help")}</p>
      </div>

      <section className="card p-4" aria-labelledby="fb-list">
        <h2 id="fb-list" className="mb-2 flex items-baseline justify-between font-medium">
          {t("features.title")}
          <span className="text-xs font-normal text-muted">{t("features.list.count", { n: buttons.length, max: MAX_BUTTONS })}</span>
        </h2>
        {loaded && buttons.length === 0 && <p className="text-sm text-muted">{t("features.list.empty")}</p>}
        <ul className="divide-y divide-border">
          {buttons.map((b) => (
            <li key={b.id} className="flex items-center gap-2 py-2">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{b.label}</div>
                <div className="truncate text-xs text-muted">
                  <span dir="ltr">{b.template}</span> · {t(KIND_KEY[b.kind])} · {t(WHERE_KEY[b.where])}
                </div>
              </div>
              <button type="button" className="btn-ghost size-11 !p-0" aria-label={t("features.list.edit", { label: b.label })} onClick={() => edit(b)}>
                <Pencil size={16} aria-hidden="true" />
              </button>
              <button type="button" className="btn-ghost size-11 !p-0 text-danger" aria-label={t("features.list.remove", { label: b.label })} onClick={() => void remove(b)}>
                <Trash2 size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      </section>

      <form onSubmit={save} className="card space-y-3 p-4" aria-labelledby="fb-form">
        <h2 id="fb-form" className="font-medium">
          {form.id === null ? t("features.form.add") : t("features.form.edit")}
        </h2>
        <div>
          <label className="label" htmlFor="fb-label">
            {t("features.form.label")}
          </label>
          <input id="fb-label" className="input" maxLength={32} value={form.label} onChange={(e) => set("label", e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="fb-kind">
            {t("features.form.kind")}
          </label>
          <select id="fb-kind" className="input" value={form.kind} onChange={(e) => set("kind", e.target.value as FeatureKind)}>
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {t(KIND_KEY[k])}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="fb-template">
            {t("features.form.template")}
          </label>
          <input
            id="fb-template"
            dir="ltr"
            autoComplete="off"
            className="input"
            maxLength={40}
            value={form.template}
            aria-invalid={!templateOk}
            aria-describedby="fb-template-help"
            onChange={(e) => set("template", e.target.value)}
          />
          <p id="fb-template-help" className={`mt-1 text-xs ${templateOk ? "text-muted" : "text-danger"}`}>
            {templateOk ? t("features.form.templateHelp") : t("features.form.invalid")}
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="fb-where">
              {t("features.form.where")}
            </label>
            <select id="fb-where" className="input" value={form.where} onChange={(e) => set("where", e.target.value as FeatureWhere)}>
              {WHERES.map((w) => (
                <option key={w} value={w}>
                  {t(WHERE_KEY[w])}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="fb-line">
              {t("features.form.line")}
            </label>
            <select id="fb-line" className="input" value={form.profile} onChange={(e) => set("profile", e.target.value)}>
              <option value="">{t("features.form.anyLine")}</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        {form.kind === "dtmf" && (
          <div>
            <label className="label" htmlFor="fb-contact">
              {t("features.form.contact")}
            </label>
            <select id="fb-contact" className="input" value={form.contact} onChange={(e) => set("contact", e.target.value)}>
              <option value="">{t("features.form.anyContact")}</option>
              {contacts.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        )}
        {error && (
          <p role="alert" className="whitespace-pre-line text-sm text-danger">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <button type="submit" className="btn-primary flex-1" disabled={busy || !form.label.trim() || !validTemplate(form.template)}>
            {t("features.form.save")}
          </button>
          {form.id !== null && (
            <button type="button" className="btn-ghost" onClick={() => setForm(BLANK)}>
              {t("features.cancel")}
            </button>
          )}
        </div>
      </form>

      <section className="card space-y-2 p-4" aria-labelledby="fb-presets">
        <h2 id="fb-presets" className="font-medium">
          {t("features.presets.title")}
        </h2>
        <p className="text-xs text-muted">{t("features.presets.help")}</p>
        {PRESETS.map((p) => (
          <button key={p.id} type="button" className="btn-ghost w-full justify-between" onClick={() => void addPreset(p.id)}>
            <span>{t("features.presets.add", { name: p.name })}</span>
            <span className="text-xs text-muted">{t("features.verify")}</span>
          </button>
        ))}
      </section>

      <ForwardingGuide />
    </div>
  );
}
