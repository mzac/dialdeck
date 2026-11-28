import { ShieldAlert } from "lucide-react";
import { describePolicy, useMyPolicy } from "../lib/policy";

/** Read-only notice for Settings: shows only when an admin restricted this account's outgoing calls. */
export default function PolicyNotice() {
  const p = useMyPolicy();
  if (!p?.restricted) return null;
  return (
    <div className="card flex items-start gap-3 p-4 text-sm" role="note" aria-label="Call restrictions">
      <ShieldAlert size={18} className="mt-0.5 shrink-0 text-warn" />
      <div>
        <p className="font-medium">Calls are restricted on this account</p>
        <p className="text-muted">{describePolicy(p)} An administrator set this.</p>
      </div>
    </div>
  );
}
