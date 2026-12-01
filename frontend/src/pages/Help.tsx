import { ChevronDown, ChevronLeft, ClipboardCopy } from "lucide-react";
import type { ReactNode } from "react";
import { buildDiagnostics } from "../components/help/diagnostics";
import SupportCard from "../components/help/SupportCard";
import { type MessageKey, useT } from "../lib/i18n";
import { SHORTCUTS } from "../lib/keyboard";
import { isAndroid, isIOS } from "../lib/platform";
import { uset } from "../lib/storage";
import { toast } from "../lib/toast";
import { useApp } from "../store";

const GET_STARTED: MessageKey[] = ["help.getStarted.account", "help.getStarted.line", "help.getStarted.mic", "help.getStarted.notifications", "help.getStarted.homeScreen", "help.getStarted.test"];

type Trouble = { id: string; title: MessageKey; lines: MessageKey[]; page?: "status" | "diag" };
const TROUBLE: Trouble[] = [
  { id: "audio", title: "help.trouble.audio.title", lines: ["help.trouble.audio.1", "help.trouble.audio.2", "help.trouble.audio.3"], page: "diag" },
  { id: "mic", title: "help.trouble.mic.title", lines: ["help.trouble.mic.chrome", "help.trouble.mic.firefox", "help.trouble.mic.safari", "help.trouble.mic.ios", "help.trouble.mic.https"], page: "diag" },
  { id: "notify", title: "help.trouble.notify.title", lines: ["help.trouble.notify.1", "help.trouble.notify.2", "help.trouble.notify.3"], page: "diag" },
  { id: "register", title: "help.trouble.register.title", lines: ["help.trouble.register.1", "help.trouble.register.2", "help.trouble.register.3"], page: "status" },
  { id: "video", title: "help.trouble.video.title", lines: ["help.trouble.video.1", "help.trouble.video.2"] },
];

const HOWTO: { id: string; title: MessageKey; lines: MessageKey[] }[] = [
  { id: "transfer", title: "help.howto.transfer.title", lines: ["help.howto.transfer.1", "help.howto.transfer.2"] },
  { id: "merge", title: "help.howto.merge.title", lines: ["help.howto.merge.1"] },
  { id: "video", title: "help.howto.video.title", lines: ["help.howto.video.1"] },
  { id: "speed", title: "help.howto.speed.title", lines: ["help.howto.speed.1"] },
  { id: "codes", title: "help.howto.codes.title", lines: ["help.howto.codes.1"] },
  { id: "paging", title: "help.howto.paging.title", lines: ["help.howto.paging.1"] },
];

/** Settings > Help. All text ships in the app: no external fetches, works offline and under BASE_PATH. */
export default function Help({ onBack }: { onBack: () => void }) {
  const t = useT();
  const setPage = useApp((s) => s.setPage);
  const touch = isIOS() || isAndroid();

  async function copy() {
    const text = await buildDiagnostics(t("help.diag.none"), t("help.diag.nothing"));
    try {
      await navigator.clipboard.writeText(text);
      toast(t("help.diag.copied"), { tone: "success" });
    } catch {
      toast(t("help.diag.failed"), { tone: "warn" });
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 pb-10">
      <div className="flex items-center gap-2">
        <button onClick={onBack} className="-ms-2 p-2 text-muted" aria-label={t("help.back")}>
          <ChevronLeft className="rtl:rotate-180" />
        </button>
        <h1 className="text-xl font-semibold">{t("help.title")}</h1>
      </div>

      <SupportCard />

      <Topic title={t("help.getStarted.title")} open>
        <ol className="list-decimal space-y-2 ps-5 text-sm">
          {GET_STARTED.map((k) => (
            <li key={k}>{t(k)}</li>
          ))}
        </ol>
        <button
          className="btn-ghost mt-3 w-full"
          onClick={() => {
            uset("checklist.hidden", null);
            toast(t("help.getStarted.checklistBack"), { tone: "success" });
          }}
        >
          {t("help.getStarted.checklist")}
        </button>
      </Topic>

      <section className="space-y-2" aria-label={t("help.trouble.title")}>
        <h2 className="px-1 text-sm font-semibold text-muted">{t("help.trouble.title")}</h2>
        {TROUBLE.map((x) => (
          <Topic key={x.id} title={t(x.title)}>
            <ul className="list-disc space-y-2 ps-5 text-sm">
              {x.lines.map((k) => (
                <li key={k}>{t(k)}</li>
              ))}
            </ul>
            {x.page && (
              <button className="btn-ghost mt-3 w-full" onClick={() => setPage(x.page!)}>
                {t(x.page === "status" ? "help.trouble.openStatus" : "help.trouble.openDiag")}
              </button>
            )}
          </Topic>
        ))}
      </section>

      <section className="space-y-2" aria-label={t("help.howto.title")}>
        <h2 className="px-1 text-sm font-semibold text-muted">{t("help.howto.title")}</h2>
        {HOWTO.map((x) => (
          <Topic key={x.id} title={t(x.title)}>
            <ul className="space-y-2 text-sm">
              {x.lines.map((k) => (
                <li key={k}>{t(k)}</li>
              ))}
            </ul>
          </Topic>
        ))}
      </section>

      {!touch && (
        <Topic title={t("help.keys.title")}>
          <p className="mb-2 text-sm text-muted">{t("help.keys.desktop")}</p>
          <dl className="space-y-2 text-sm">
            {SHORTCUTS.map((s) => (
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
        </Topic>
      )}

      <section className="card space-y-3 p-4">
        <h2 className="font-semibold">{t("help.diag.title")}</h2>
        <p className="text-sm text-muted">{t("help.diag.intro")}</p>
        <button className="btn-primary w-full" onClick={() => void copy()}>
          <ClipboardCopy size={16} /> {t("help.diag.copy")}
        </button>
      </section>
    </div>
  );
}

function Topic({ title, children, open }: { title: string; children: ReactNode; open?: boolean }) {
  return (
    <details className="card group" open={open}>
      <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 px-4 py-2 font-medium [&::-webkit-details-marker]:hidden">
        <span className="min-w-0">{title}</span>
        <ChevronDown size={18} className="shrink-0 text-muted transition-transform group-open:rotate-180" />
      </summary>
      <div className="px-4 pb-4">{children}</div>
    </details>
  );
}
