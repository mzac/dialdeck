import { useState } from "react";
import { testLdap } from "../../lib/ldapApi";

/** "Test connection" for the LDAP settings group. Integrator: mount under the "Directory (LDAP)" group in AdminSettings. */
export default function LdapSection() {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ ok: boolean; message: string } | null>(null);
  const run = async () => {
    setBusy(true);
    setRes(null);
    try {
      setRes(await testLdap());
    } catch (e) {
      setRes({ ok: false, message: e instanceof Error ? e.message : "Test failed" });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-3 space-y-2">
      <p className="text-sm text-muted">Save your changes first: the test uses the saved settings.</p>
      <button type="button" className="btn-ghost min-h-11 px-4" disabled={busy} onClick={() => void run()}>
        {busy ? "Testing…" : "Test connection"}
      </button>
      {res && (
        <p role="status" aria-label="LDAP test result" className={`text-sm ${res.ok ? "text-ok" : "text-danger"}`}>
          {res.message}
        </p>
      )}
    </div>
  );
}
