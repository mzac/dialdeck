import { X } from "lucide-react";
import { useEffect } from "react";
import { useT } from "../lib/i18n";
import { SHORTCUTS, useShortcutSheet } from "../lib/keyboard";

/** The keyboard shortcut list, opened with `?`. Rendered from SHORTCUTS, the same table the Help page uses. Mount once. */
export default function ShortcutSheet() {
  const t = useT();
  const open = useShortcutSheet((s) => s.open);
  const close = () => useShortcutSheet.setState({ open: false });
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && useShortcutSheet.setState({ open: false });
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center">
      <button aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default" onClick={close} />
      <div role="dialog" aria-modal="true" aria-label={t("onboarding.keys.title")} className="relative max-h-[85vh] w-full max-w-md space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-5 pb-8 sm:rounded-2xl">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">{t("onboarding.keys.title")}</h2>
          <button type="button" aria-label={t("onboarding.keys.close")} className="p-2 text-muted" onClick={close}>
            <X size={20} />
          </button>
        </div>
        <dl className="space-y-2 text-sm">
          {[...SHORTCUTS, { keys: ["?"], label: "onboarding.keys.help" as const }].map((s) => (
            <div key={s.label} className="flex items-start justify-between gap-3">
              <dt className="min-w-0">{t(s.label)}</dt>
              <dd className="flex shrink-0 flex-wrap justify-end gap-1">
                {s.keys.map((k) => (
                  <kbd key={k} className="rounded border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-xs">
                    {k}
                  </kbd>
                ))}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
