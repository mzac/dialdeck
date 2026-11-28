import { useState } from "react";
import { useT } from "../../lib/i18n";
import { testLdap } from "../../lib/ldapApi";

/** "Test connection" for the LDAP settings group. */
export default function LdapSection() {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ ok: boolean; message: string } | null>(null);
  const run = async () => {
    setBusy(true);
    setRes(null);
    try {
      setRes(await testLdap());
    } catch (e) {
      setRes({ ok: false, message: e instanceof Error ? e.message : t("directory.ldap.failed") });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-3 space-y-2">
      <p className="text-sm text-muted">{t("directory.ldap.saveFirst")}</p>
      <button type="button" className="btn-ghost min-h-11 px-4" disabled={busy} onClick={() => void run()}>
        {busy ? t("directory.ldap.testing") : t("directory.ldap.test")}
      </button>
      {res && (
        <p role="status" aria-label={t("directory.ldap.resultAria")} className={`text-sm ${res.ok ? "text-ok" : "text-danger"}`}>
          {res.message}
        </p>
      )}
    </div>
  );
}
