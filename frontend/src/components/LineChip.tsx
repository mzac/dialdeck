import { Check, ChevronDown, X } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { COLOR_NAMES, LINE_COLORS, lineColorOf } from "../lib/lineColor";
import { useApp } from "../store";
import { type MessageKey, useT } from "../lib/i18n";

/** Dialer: the outgoing line as a colour chip. Tap to open a sheet and switch line. */
export function LineChip() {
  const t = useT();
  const { profiles, activeProfileId, setActiveProfile } = useApp();
  const [open, setOpen] = useState(false);
  const usable = profiles.filter((p) => p.is_enabled);
  const active = usable.find((p) => p.id === activeProfileId) ?? usable[0];
  if (!active) return null;
  return (
    <>
      <button
        type="button"
        aria-label={t("shell.line.account")}
        aria-haspopup="dialog"
        data-line-color={lineColorOf(profiles, active.id)}
        className="input flex min-w-0 flex-1 items-center gap-2 py-2 text-start text-sm"
        onClick={() => setOpen(true)}
      >
        <span aria-hidden="true" className="h-3 w-3 shrink-0 rounded-full" style={{ backgroundColor: lineColorOf(profiles, active.id) }} />
        <span className="min-w-0 flex-1 truncate">
          {active.label} · {active.username}
        </span>
        <ChevronDown size={16} className="shrink-0 text-muted" />
      </button>
      {open && (
        <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center" onClick={() => setOpen(false)}>
          <div role="dialog" aria-label={t("shell.line.choose")} className="pb-safe w-full max-w-md rounded-t-2xl bg-surface p-4 md:rounded-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-2 flex items-center justify-between">
              <h2 className="font-semibold">{t("shell.line.callFrom")}</h2>
              <button aria-label={t("common.close")} className="p-2 text-muted" onClick={() => setOpen(false)}>
                <X size={18} />
              </button>
            </div>
            <ul className="divide-y divide-border">
              {usable.map((p) => (
                <li key={p.id}>
                  <button
                    className="flex min-h-12 w-full items-center gap-3 py-2 text-start"
                    aria-label={t("shell.line.line", { label: p.label })}
                    onClick={() => {
                      setActiveProfile(p.id);
                      setOpen(false);
                    }}
                  >
                    <span aria-hidden="true" className="h-3.5 w-3.5 shrink-0 rounded-full" style={{ backgroundColor: p.color }} />
                    <span className="min-w-0 flex-1 truncate">
                      {p.label}
                      {!(p as { shared?: boolean }).shared && ` · ${p.username}`}
                    </span>
                    {p.id === active.id && <Check size={18} className="text-accent" />}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </>
  );
}

/** Account form: choose the line colour. Saves by itself. */
export function LineColorPicker({ profileId, userId, current }: { profileId: number; userId?: number; current?: string }) {
  const t = useT();
  const base = userId !== undefined ? `/api/users/${userId}/profiles/${profileId}/settings` : `/api/profiles/${profileId}/settings`;
  const loadProfiles = useApp((s) => s.loadProfiles);
  const [value, setValue] = useState(current ?? "");
  const [err, setErr] = useState("");
  async function pick(c: string) {
    const prev = value;
    setValue(c);
    setErr("");
    try {
      await api.put(base, { color: c });
      if (userId === undefined) await loadProfiles();
    } catch (e) {
      setValue(prev);
      setErr(String((e as Error).message ?? e));
    }
  }
  return (
    <div>
      <div className="label">{t("shell.line.colour")}</div>
      <div role="radiogroup" aria-label={t("shell.line.colour")} className="flex flex-wrap gap-2">
        {LINE_COLORS.map((c) => (
          <button
            key={c}
            type="button"
            role="radio"
            aria-checked={value === c}
            aria-label={t("shell.line.colourNamed", { colour: t(`shell.colour.${COLOR_NAMES[c]!.toLowerCase()}` as MessageKey) })}
            onClick={() => void pick(c)}
            className={`flex h-9 w-9 items-center justify-center rounded-full ${value === c ? "ring-2 ring-text ring-offset-2 ring-offset-surface" : ""}`}
            style={{ backgroundColor: c }}
          >
            {value === c && <Check size={16} className="text-black/80" />}
          </button>
        ))}
      </div>
      {err && <p className="mt-1 text-sm text-danger">{err}</p>}
    </div>
  );
}
