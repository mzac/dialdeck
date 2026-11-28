import { Hash, PhoneForwarded, PhoneIncoming, Phone as PhoneIcon } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { PLACEHOLDER_KEY, runFeature, useFeatures } from "../lib/features";
import { type FeatureButton, type Placeholder, placeholdersOf, visibleButtons } from "../lib/featurePresets";
import { matchContact } from "../lib/contacts";
import { useT } from "../lib/i18n";
import { type Call, usePhone } from "../phone/engine";
import { useApp } from "../store";

const ICON = { dial: PhoneIcon, dtmf: Hash, transfer: PhoneForwarded, pickup: PhoneIncoming } as const;

/**
 * The user's feature-code buttons as a chip row, styled like the compact page buttons.
 * `where="phone"`: dial and pickup buttons for the active line (Phone screen, above the favorites).
 * `where="incall"`: DTMF and transfer buttons for `call`, plus any scoped to the contact on that call (InCall).
 * A button whose code has placeholders asks for them in a small inline form first. Renders nothing without buttons.
 */
export default function FeatureStrip({ where, call }: { where: "phone" | "incall"; call?: Call }) {
  const t = useT();
  const activeId = useApp((s) => s.activeProfileId);
  const profileId = where === "incall" ? (call?.profileId ?? activeId) : activeId;
  const loaded = useFeatures((s) => s.loaded);
  const all = useFeatures(useShallow((s) => s.buttons));
  const reg = usePhone((s) => (profileId === null ? undefined : s.regByProfile[profileId]?.reg));
  const [asking, setAsking] = useState<FeatureButton | null>(null);
  useEffect(() => {
    void useFeatures.getState().load().catch(() => {});
  }, []);

  const remote = call?.remote ?? "";
  const contactId = useMemo(() => {
    const c = where === "incall" && remote ? matchContact(remote)?.contact : undefined;
    return c && !c.source ? c.id : null;
  }, [where, remote]);
  const buttons = useMemo(() => visibleButtons(all, { where, profileId, contactId }), [all, where, profileId, contactId]);
  // a prompt for a button that went away (line switch, call ended) closes itself
  const shown = asking && buttons.some((b) => b.id === asking.id) ? asking : null;
  if (!loaded || buttons.length === 0) return null;

  const needsCall = where === "incall";
  const disabled = needsCall ? !call || call.state !== "active" : reg !== "registered";
  const ctx = { profileId, callId: call?.id };
  const press = (b: FeatureButton) => {
    if (placeholdersOf(b.template).length) setAsking(b);
    else void runFeature(b, {}, ctx);
  };

  return (
    <div className="mb-1">
      <div role="group" aria-label={t("features.title")} className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none]">
        {buttons.map((b) => {
          const Icon = ICON[b.kind];
          return (
            <button
              key={b.id}
              type="button"
              disabled={disabled}
              aria-label={b.label}
              aria-pressed={shown?.id === b.id}
              onClick={() => press(b)}
              className="flex h-11 shrink-0 items-center gap-2 rounded-full bg-surface-2 px-4 text-sm font-medium transition active:scale-[0.98] disabled:opacity-50 aria-pressed:ring-2 aria-pressed:ring-accent"
            >
              <Icon size={16} aria-hidden="true" />
              <span className="max-w-[8rem] truncate">{b.label}</span>
            </button>
          );
        })}
      </div>
      {shown && (
        <PlaceholderForm
          key={shown.id}
          button={shown}
          onCancel={() => setAsking(null)}
          onSubmit={async (values) => {
            if (await runFeature(shown, values, ctx)) setAsking(null);
          }}
        />
      )}
    </div>
  );
}

function PlaceholderForm({
  button,
  onSubmit,
  onCancel,
}: {
  button: FeatureButton;
  onSubmit: (v: Partial<Record<Placeholder, string>>) => void | Promise<void>;
  onCancel: () => void;
}) {
  const t = useT();
  const fields = placeholdersOf(button.template);
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => first.current?.focus(), []);
  const [values, setValues] = useState<Partial<Record<Placeholder, string>>>({});
  const ready = fields.every((f) => (values[f] ?? "").trim());
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) void onSubmit(values);
  };
  return (
    <form onSubmit={submit} className="card mt-1 flex flex-wrap items-center gap-2 p-2" aria-label={button.label}>
      {fields.map((f, i) => (
        <input
          key={f}
          dir="ltr"
          inputMode="tel"
          ref={i === 0 ? first : undefined}
          autoComplete="off"
          className="input min-w-0 flex-1"
          aria-label={t(PLACEHOLDER_KEY[f])}
          placeholder={t(PLACEHOLDER_KEY[f])}
          value={values[f] ?? ""}
          onChange={(e) => setValues((v) => ({ ...v, [f]: e.target.value }))}
        />
      ))}
      <button type="submit" disabled={!ready} className="btn-primary h-11 px-4">
        {t("features.go")}
      </button>
      <button type="button" onClick={onCancel} className="btn-ghost h-11 px-3">
        {t("features.cancel")}
      </button>
      {button.kind === "transfer" && <p className="w-full text-xs text-muted">{t("features.park.hint")}</p>}
    </form>
  );
}
