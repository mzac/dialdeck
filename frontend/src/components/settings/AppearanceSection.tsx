import { Monitor, Moon, Palette, Smartphone, Sun } from "lucide-react";
import { type MessageKey, useT } from "../../lib/i18n";
import { ACCENT_SWATCH, ACCENTS, setAppearance, useAppearance, type Accent, type Density, type ThemeMode } from "../../lib/theme";
import { Segmented, SettingsCard, Toggle } from "./ui";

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
  return (
    <SettingsCard ariaLabel={t("appearance.title")} title={t("appearance.title")} icon={Palette}>
      <Segmented
        label={t("appearance.theme")}
        value={a.mode}
        onChange={(mode) => setAppearance({ mode })}
        options={MODES.map(([id, icon, key]) => ({ id, icon, label: t(key) }))}
        className="grid grid-cols-2 gap-2 sm:grid-cols-4"
      />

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

      <Toggle label={t("appearance.contrast")} help={t("appearance.contrast.hint")} checked={a.highContrast} onChange={(highContrast) => setAppearance({ highContrast })} />

      <Segmented label={t("appearance.density")} value={a.density} onChange={(density) => setAppearance({ density })} options={DENSITIES.map(([id, key]) => ({ id, label: t(key) }))} />
      <p className="text-xs text-muted">{t("appearance.device")}</p>
    </SettingsCard>
  );
}
