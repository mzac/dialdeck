import { ShieldAlert } from "lucide-react";
import { describePolicy, useMyPolicy } from "../lib/policy";
import { useT } from "../lib/i18n";

/** Read-only notice for Settings: shows only when an admin restricted this account's outgoing calls. */
export default function PolicyNotice() {
  const t = useT();
  const p = useMyPolicy();
  if (!p?.restricted) return null;
  return (
    <div className="card flex items-start gap-3 p-4 text-sm" role="note" aria-label={t("shell.policy.noticeAria")}>
      <ShieldAlert size={18} className="mt-0.5 shrink-0 text-warn" />
      <div>
        <p className="font-medium">{t("shell.policy.noticeTitle")}</p>
        <p className="text-muted">{describePolicy(p)} {t("shell.policy.setBy")}</p>
      </div>
    </div>
  );
}
