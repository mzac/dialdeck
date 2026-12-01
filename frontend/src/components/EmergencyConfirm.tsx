import { Siren, X } from "lucide-react";
import Ltr from "./Ltr";
import Sheet from "./Sheet";
import { useT } from "../lib/i18n";

/** Bottom sheet shown once per emergency call attempt. Render it with the state from `useEmergencyConfirm()`. */
export default function EmergencyConfirm({ number, onConfirm, onCancel }: { number: string | null; onConfirm: () => void; onCancel: () => void }) {
  const t = useT();
  if (!number) return null;
  return (
    <Sheet label={t("shell.emerg.title")} onClose={onCancel} z="z-50">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-lg font-semibold text-danger">
          <Siren size={20} /> <Ltr>{t("shell.emerg.calling", { number })}</Ltr>
        </h2>
        <button type="button" aria-label={t("common.close")} className="p-2 text-muted" onClick={onCancel}>
          <X size={20} />
        </button>
      </div>
      <p className="text-sm">{t("shell.emerg.note", { number })}</p>
      <div className="flex gap-2">
        <button className="btn-primary flex-1 bg-danger" onClick={onConfirm}>
          {t("shell.emerg.call", { number })}
        </button>
        <button className="btn-ghost flex-1" onClick={onCancel}>
          {t("shell.common.cancel")}
        </button>
      </div>
    </Sheet>
  );
}
