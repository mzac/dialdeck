import { lazy, Suspense, useEffect } from "react";
import IncomingCall from "./components/IncomingCall";
import Layout from "./components/Layout";
import { useKeyboard } from "./lib/keyboard";
import { phone, usePhone } from "./phone/engine";
import ChangePassword from "./pages/ChangePassword";
import Login from "./pages/Login";
import PhonePage from "./pages/Phone";
import Recents from "./pages/Recents";
import { claimPhone, releasePhone, takeOverPhone, useTab } from "./lib/tabLock";
import { useUpdateAvailable } from "./lib/version";

// Rarely-visited pages load on demand; Phone, Recents and Layout stay in the main bundle.
const More = lazy(() => import("./pages/More"));
const Profiles = lazy(() => import("./pages/Profiles"));
const Diagnostics = lazy(() => import("./pages/Diagnostics"));
const StatusPage = lazy(() => import("./pages/Status"));
const Users = lazy(() => import("./pages/Users"));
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
  // Only one tab per browser owns the phone (Web Locks); the others show a notice.
  const tab = useTab((s) => s.state);
  useEffect(() => {
    if (ready) claimPhone();
    else releasePhone();
  }, [ready]);
  const owner = ready && tab === "active";
  useEffect(() => {
    if (!owner) {
      void phone.disconnect();
      return;
    }
    phone.sync(enabledKey ? enabledKey.split(",").map(Number) : [], activeProfileId);
  }, [owner, enabledKey, activeProfileId]);
  const updateAvailable = useUpdateAvailable();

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

  if (tab === "other") {
    return (
      <Layout>
        <div role="alert" className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
          <p className="text-lg font-semibold">DialDeck is active in another tab</p>
          <p className="max-w-sm text-sm text-muted">Only one tab can use the phone at a time.</p>
          <button className="btn-primary" onClick={takeOverPhone}>
            Use here
          </button>
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <Suspense fallback={<div className="p-6 text-center text-muted">Loading…</div>}>
      {page === "phone" && <PhonePage />}
      {page === "recents" && <Recents />}
      {page === "profiles" && <Profiles />}
      {page === "more" && <More />}
      {page === "users" && (user.role === "admin" ? <Users /> : <PhonePage />)}
      {page === "status" && <StatusPage />}
      {page === "diag" && <Diagnostics />}
      </Suspense>
      <IncomingCall />
      {authLost && inCall && (
        <div role="status" className="fixed inset-x-4 top-3 z-50 rounded-lg bg-surface-2 px-3 py-2 text-center text-sm text-muted shadow">
          Signed out, finish your call
        </div>
      )}
      {updateAvailable && !inCall && (
        <div role="status" className="fixed inset-x-3 bottom-20 z-30 mx-auto flex max-w-md items-center gap-3 rounded-xl bg-surface-2 px-4 py-3 text-sm shadow-lg md:bottom-4">
          <span className="flex-1">A new version of DialDeck is available.</span>
          <button className="font-semibold text-accent underline" onClick={() => location.reload()}>
            Reload
          </button>
        </div>
      )}
    </Layout>
  );
}
