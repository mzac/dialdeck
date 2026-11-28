// Tell the user when the server has a newer DialDeck than the one loaded in this tab.
import { useEffect, useState } from "react";
import { api } from "../api";

declare const __APP_VERSION__: string;
const BUILT = typeof __APP_VERSION__ === "string" ? __APP_VERSION__ : "dev";

export function useUpdateAvailable(): boolean {
  const [stale, setStale] = useState(false);
  useEffect(() => {
    if (BUILT === "dev") return; // dev builds have nothing to compare against
    let alive = true;
    const check = () =>
      api
        .get<{ version: string }>("/api/version")
        .then((r) => alive && r.version && setStale(r.version !== BUILT))
        .catch(() => {});
    const onVis = () => document.visibilityState === "visible" && void check();
    void check();
    const t = window.setInterval(check, 10 * 60 * 1000);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      alive = false;
      clearInterval(t);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, []);
  return stale;
}
