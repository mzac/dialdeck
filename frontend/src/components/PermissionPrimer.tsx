import { Bell, Mic } from "lucide-react";
import { useState } from "react";
import { useT } from "../lib/i18n";

export type PrimerKind = "mic" | "notifications";
const COPY = {
  mic: { icon: Mic, label: "shell.primer.mic.label", title: "shell.primer.mic.title", body: ["shell.primer.mic.body1", "shell.primer.mic.body2"] },
  notifications: {
    icon: Bell,
    label: "shell.primer.notifications.label",
    title: "shell.primer.notifications.title",
    body: ["shell.primer.notifications.body1", "shell.primer.notifications.body2"],
  },
} as const;

const KEY = (k: PrimerKind) => `dialdeck.primed.${k}`;
export const wasPrimed = (k: PrimerKind) => {
  try {
    return localStorage.getItem(KEY(k)) === "1";
  } catch {
    return false;
  }
};
const markPrimed = (k: PrimerKind) => {
  try {
    localStorage.setItem(KEY(k), "1");
  } catch {
    /* ignore */
  }
};

/** Explains a permission before the browser prompt. Calls onContinue (then run the real prompt) or onCancel. */
export function PermissionPrimer({ kind, onContinue, onCancel }: { kind: PrimerKind; onContinue: () => void; onCancel: () => void }) {
  const t = useT();
  const c = COPY[kind];
  const Icon = c.icon;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-3 sm:items-center" role="dialog" aria-modal="true" aria-label={t(c.label)}>
      <div className="card w-full max-w-sm space-y-3 p-5">
        <Icon size={28} className="text-accent" />
        <h2 className="text-lg font-semibold">{t(c.title)}</h2>
        {c.body.map((b) => (
          <p key={b} className="text-sm text-muted">
            {t(b)}
          </p>
        ))}
        <div className="flex gap-3 pt-1">
          <button className="btn-ghost flex-1" onClick={onCancel}>
            {t("shell.primer.notNow")}
          </button>
          <button
            className="btn-primary flex-1"
            onClick={() => {
              markPrimed(kind);
              onContinue();
            }}
          >
            {t("shell.primer.continue")}
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * Hook: `const { ask, primer } = usePrimer()`; render `{primer}` once, call `ask("mic", doPrompt)`.
 * The explainer shows once per kind per browser; afterwards doPrompt runs straight away.
 */
export function usePrimer() {
  const [pending, setPending] = useState<{ kind: PrimerKind; run: () => void } | null>(null);
  const ask = (kind: PrimerKind, run: () => void) => (wasPrimed(kind) ? run() : setPending({ kind, run }));
  const primer = pending ? (
    <PermissionPrimer
      kind={pending.kind}
      onCancel={() => setPending(null)}
      onContinue={() => {
        const run = pending.run;
        setPending(null);
        run();
      }}
    />
  ) : null;
  return { ask, primer };
}
