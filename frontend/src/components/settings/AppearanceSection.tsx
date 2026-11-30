import { Monitor, Moon, Smartphone, Sun } from "lucide-react";
import { type MessageKey, useT } from "../../lib/i18n";
import { ACCENT_SWATCH, ACCENTS, setAppearance, useAppearance, type Accent, type Density, type ThemeMode } from "../../lib/theme";

const MODES: [ThemeMode, typeof Sun, MessageKey][] = [
  ["system", Monitor, "appearance.theme.system"],
  ["light", Sun, "appearance.theme.light"],
  ["dark", Moon, "appearance.theme.dark"],
  ["amoled", Smartphone, "appearance.theme.amoled"],
];
const DENSITIES: [Density, MessageKey][] = [
  ["comfortable", "appearance.density.comfortable"],
  ["compact", "appearance.density.compact"],
];
const ACCENT_LABEL: Record<Accent, MessageKey> = {
  sky: "appearance.accent.sky",
  violet: "appearance.accent.violet",
  emerald: "appearance.accent.emerald",
  rose: "appearance.accent.rose",
  amber: "appearance.accent.amber",
  slate: "appearance.accent.slate",
};

/** Theme, accent colour, high contrast and density. Per device (localStorage); lib/theme.ts applies them to <html>. */
export default function AppearanceSection() {
  const t = useT();
  const a = useAppearance();
  const on = "bg-accent text-accent-fg";
  return (
    <section className="card space-y-4 p-4" aria-label={t("appearance.title")}>
      <div>
        <h2 className="mb-2 font-semibold">{t("appearance.title")}</h2>
        <div className="label">{t("appearance.theme")}</div>
        <div role="radiogroup" aria-label={t("appearance.theme")} className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {MODES.map(([id, Icon, key]) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={a.mode === id}
              onClick={() => setAppearance({ mode: id })}
              className={`btn px-2 text-sm ${a.mode === id ? on : "bg-surface-2"}`}
            >
              <Icon size={16} aria-hidden="true" /> {t(key)}
            </button>
          ))}
        </div>
      </div>

      <div>
        <div className="label">{t("appearance.accent")}</div>
        <div role="radiogroup" aria-label={t("appearance.accent")} className="flex flex-wrap gap-2">
          {ACCENTS.map((id) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={a.accent === id}
              aria-label={t(ACCENT_LABEL[id])}
              title={t(ACCENT_LABEL[id])}
              onClick={() => setAppearance({ accent: id })}
              className={`flex h-11 w-11 items-center justify-center rounded-full border-2 ${a.accent === id ? "border-text" : "border-transparent"}`}
            >
              <span className="h-7 w-7 rounded-full" style={{ backgroundColor: ACCENT_SWATCH[id] }} />
              {a.accent === id && <span className="sr-only">✓</span>}
            </button>
          ))}
        </div>
      </div>

      <label className="flex items-start gap-3">
        <input type="checkbox" className="mt-1 h-5 w-5 accent-accent" checked={a.highContrast} onChange={(e) => setAppearance({ highContrast: e.target.checked })} />
        <span className="min-w-0">
          <span className="block text-sm font-medium">{t("appearance.contrast")}</span>
          <span className="block text-sm text-muted">{t("appearance.contrast.hint")}</span>
        </span>
      </label>

      <div>
        <div className="label">{t("appearance.density")}</div>
        <div role="radiogroup" aria-label={t("appearance.density")} className="grid grid-cols-2 gap-2">
          {DENSITIES.map(([id, key]) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={a.density === id}
              onClick={() => setAppearance({ density: id })}
              className={`btn px-2 text-sm ${a.density === id ? on : "bg-surface-2"}`}
            >
              {t(key)}
            </button>
          ))}
        </div>
      </div>
      <p className="text-xs text-muted">{t("appearance.device")}</p>
    </section>
  );
}
