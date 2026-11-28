import { useCallback, useEffect, useState } from "react";

export type MicStatus = "ok" | "blocked" | "insecure" | "unknown";

/** Pre-flight for the microphone: secure context + permission state (where the browser can tell us). */
export function useMicCheck(enabled: boolean) {
  const [status, setStatus] = useState<MicStatus>("unknown");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!enabled) return;
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setStatus("insecure");
      return;
    }
    let perm: PermissionStatus | null = null;
    const apply = () => setStatus(perm?.state === "denied" ? "blocked" : "ok");
    navigator.permissions
      ?.query({ name: "microphone" as PermissionName })
      .then((p) => {
        perm = p;
        apply();
        p.onchange = apply;
      })
      .catch(() => setStatus("ok")); // Safari/Firefox can't say: assume fine
    return () => {
      if (perm) perm.onchange = null;
    };
  }, [enabled]);

  const allow = useCallback(async () => {
    setError("");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      s.getTracks().forEach((t) => t.stop());
      setStatus("ok");
    } catch (e) {
      setStatus("blocked");
      setError((e as Error).name === "NotFoundError" ? "No microphone found." : "Still blocked. Use the lock icon in the address bar.");
    }
  }, []);

  return { status, error, allow };
}
