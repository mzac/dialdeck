import { useT } from "../lib/i18n";
import { exitDemo, useDemo } from "../phone/demo";

/** Strip shown while demo mode is on. Mount once in the Layout, above the page content. */
export default function DemoBanner() {
  const t = useT();
  const active = useDemo((s) => s.active);
  if (!active) return null;
  return (
    <div role="status" className="flex items-center justify-between gap-3 bg-accent px-4 py-2 text-sm text-white">
      <span className="min-w-0">
        <strong>{t("onboarding.demo.banner")}</strong> <span className="opacity-90">{t("onboarding.demo.bannerHint")}</span>
      </span>
      <button type="button" className="shrink-0 rounded-md bg-white/20 px-3 py-1 font-medium" onClick={exitDemo}>
        {t("onboarding.demo.exit")}
      </button>
    </div>
  );
}
