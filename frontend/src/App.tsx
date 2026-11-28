import { useEffect } from "react";
import IncomingCall from "./components/IncomingCall";
import Layout from "./components/Layout";
import { useKeyboard } from "./lib/keyboard";
import { phone, usePhone } from "./phone/engine";
import ChangePassword from "./pages/ChangePassword";
import Login from "./pages/Login";
import More from "./pages/More";
import PhonePage from "./pages/Phone";
import Profiles from "./pages/Profiles";
import Recents from "./pages/Recents";
import Diagnostics from "./pages/Diagnostics";
import StatusPage from "./pages/Status";
import Users from "./pages/Users";
import { takeDialParam } from "./lib/dialParam";
import { useApp } from "./store";

export default function App() {
  const { user, page, activeProfileId, profiles, loadMe, loadProfiles, loadStatus, loadFavorites } = useApp();
  const ready = !!user && !user.must_change_password;

  useEffect(() => {
    void loadMe();
    // Opened from a call notification: switch to the called account so the call reaches us.
    const openFrom = (url: string) => {
      const pid = Number(new URL(url, location.origin).searchParams.get("call"));
      if (pid) useApp.getState().setActiveProfile(pid);
      useApp.getState().setPage("phone");
      history.replaceState(null, "", "/#phone");
    };
    if (location.search.includes("call=")) openFrom(location.href);
    // Click-to-call: /?dial=NUMBER (also tel:/sip: protocol handler)
    const dial = takeDialParam();
    if (dial) {
      sessionStorage.setItem("dialdeck.dial", dial);
      useApp.getState().setPage("phone");
    }
    const onMsg = (e: MessageEvent) => e.data?.type === "open" && openFrom(e.data.url);
    navigator.serviceWorker?.addEventListener("message", onMsg);
    return () => navigator.serviceWorker?.removeEventListener("message", onMsg);
  }, [loadMe]);

  useEffect(() => {
    if (!ready) return;
    void loadProfiles();
    void loadFavorites();
    void loadStatus();
    const t = window.setInterval(loadStatus, 10000);
    return () => clearInterval(t);
  }, [ready, loadProfiles, loadStatus, loadFavorites]);

  // Keep the phone registered on every enabled profile (so all of them ring), whatever page is showing.
  // The active profile is the outgoing line.
  const enabledKey = profiles.filter((p) => p.is_enabled).map((p) => p.id).join(",");
  useEffect(() => {
    if (!ready) {
      void phone.disconnect();
      return;
    }
    phone.sync(enabledKey ? enabledKey.split(",").map(Number) : [], activeProfileId);
  }, [ready, enabledKey, activeProfileId]);

  useKeyboard(ready);

  // Ask before closing the tab during a call.
  const inCall = usePhone((s) => !!s.call && s.call.state !== "ended");
  // Session expired: sign out now, or after the current call (the media socket outlives the login cookie).
  const authLost = useApp((s) => s.authLost);
  const dropSession = useApp((s) => s.dropSession);
  useEffect(() => {
    if (authLost && !inCall) dropSession();
  }, [authLost, inCall, dropSession]);
  useEffect(() => {
    if (!inCall) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [inCall]);

  if (user === undefined) return <div className="flex h-full items-center justify-center text-muted">Loading…</div>;
  if (!user) return <Login />;
  if (user.must_change_password) return <ChangePassword forced />;

  return (
    <Layout>
      {page === "phone" && <PhonePage />}
      {page === "recents" && <Recents />}
      {page === "profiles" && <Profiles />}
      {page === "more" && <More />}
      {page === "users" && (user.role === "admin" ? <Users /> : <PhonePage />)}
      {page === "status" && <StatusPage />}
      {page === "diag" && <Diagnostics />}
      <IncomingCall />
      {authLost && inCall && (
        <div role="status" className="fixed inset-x-4 top-3 z-50 rounded-lg bg-surface-2 px-3 py-2 text-center text-sm text-muted shadow">
          Signed out, finish your call
        </div>
      )}
    </Layout>
  );
}
