import { lazy, Suspense, useEffect, useState } from "react";
import { SearchSheetHost } from "./components/SearchSheet";
import Provision, { provisionToken } from "./pages/Provision";
import { ContactSheetHost } from "./components/ContactSheet";
import Toaster from "./components/Toaster";
import PostCallSheet from "./components/PostCallSheet";
import { useContacts } from "./lib/contactsStore";
import IncomingCall from "./components/IncomingCall";
import IntercomBanner from "./components/IntercomBanner";
import { refreshIntercomData, registerIntercom } from "./lib/intercom";
import { registerPrivacyHeader } from "./lib/privacy";
import { setRingOverride } from "./phone/tones";
import { ringOverrideFor } from "./lib/alertInfo";
import Layout from "./components/Layout";
import { parseCallIntent } from "./lib/push";
import { useKeyboard } from "./lib/keyboard";
import "./lib/userReset";
import { phone, usePhone } from "./phone/engine";
import ChangePassword from "./pages/ChangePassword";
import Login from "./pages/Login";
import PhonePage from "./pages/Phone";
import Recents from "./pages/Recents";
import { announceCall, claimPhone, releasePhone, takeOverPhone, useTab } from "./lib/tabLock";
import { useUpdateAvailable } from "./lib/version";

// Rarely-visited pages load on demand; Phone, Recents and Layout stay in the main bundle.
const Contacts = lazy(() => import("./pages/Contacts"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const Profiles = lazy(() => import("./pages/Profiles"));
const Account = lazy(() => import("./pages/Account"));
const AdminBoard = lazy(() => import("./pages/AdminBoard"));
const Diagnostics = lazy(() => import("./pages/Diagnostics"));
const StatusPage = lazy(() => import("./pages/Status"));
const Users = lazy(() => import("./pages/Users"));
const AdminSettings = lazy(() => import("./pages/AdminSettings"));
const AdminDirectory = lazy(() => import("./pages/AdminDirectory"));
const Logs = lazy(() => import("./pages/Logs"));
const FeatureButtons = lazy(() => import("./pages/FeatureButtons"));
const CallDetail = lazy(() => import("./pages/CallDetail"));
import { loadRingtones } from "./lib/ringtones";
import { takeDialParam } from "./lib/dialParam";
import { passkeyReauth, type PasskeyList } from "./lib/webauthn";
import { setPasskeyUnlock } from "./lib/unlock";
import { api } from "./api";
import LeaveNoteHost from "./components/LeaveNoteHost";
import DemoBanner from "./components/DemoBanner";
import ShortcutSheet from "./components/ShortcutSheet";
import WhatsNew from "./components/WhatsNew";
import { watchHeadset } from "./lib/webhid";
import { useApp } from "./store";
import { useDialer } from "./lib/dialer";

export default function App() {
  const { user, page, activeProfileId, profiles, loadMe, loadProfiles, loadStatus, loadFavorites } = useApp();
  const ready = !!user && !user.must_change_password;

  useEffect(() => {
    void loadMe();
    // Opened from a call notification: switch to the called account so the call reaches us.
    const openFrom = (url: string, answer = false, caller?: string) => {
      const intent = parseCallIntent(url);
      // Reminder notification: ?dial=<n> pre-fills the dialer (a fresh window reads it from its own URL instead).
      try {
        const n = new URL(url, location.href).searchParams.get("dial");
        const digits = n ? n.replace(/[^0-9+*#]/g, "") : "";
        if (digits) {
          // fill the dialer directly (it may already be open); never dial. Drop any stale stored copy.
          useDialer.getState().setNumber(digits);
          sessionStorage.removeItem("dialdeck.dial");
        }
      } catch {
        /* not a URL */
      }
      if (intent) useApp.getState().setActiveProfile(intent.profile);
      // Answering only ever comes from the service worker (the notification's Answer button), never from the URL.
      if (intent && answer) phone.autoAnswerNext(intent.profile, 10000, caller);
      useApp.getState().setPage("phone");
      history.replaceState(null, "", "#phone");
    };
    if (location.search.includes("call=")) openFrom(location.href);
    // Click-to-call: /?dial=NUMBER (also tel:/sip: protocol handler)
    const dial = takeDialParam();
    if (dial) {
      sessionStorage.setItem("dialdeck.dial", dial);
      useApp.getState().setPage("phone");
    }
    const onMsg = (e: MessageEvent) => {
      if (e.data?.type !== "open") return;
      openFrom(e.data.url, e.data.answer === true && Date.now() - Number(e.data.ts) < 10000,
        typeof e.data.caller === "string" ? e.data.caller : undefined,
      );
    };
    navigator.serviceWorker?.addEventListener("message", onMsg);
    navigator.serviceWorker?.controller?.postMessage({ type: "ready" }); // a window opened by the notification gets its intent now
    return () => navigator.serviceWorker?.removeEventListener("message", onMsg);
  }, [loadMe]);

  useEffect(() => {
    if (!ready) return;
    void loadProfiles();
    void loadFavorites();
    void loadStatus();
    void loadRingtones();
    void useContacts.getState().load();
    watchHeadset(); // K3: a paired WebHID headset reconnects without opening Settings (idempotent)
    // M3 + M1: the app lock offers a passkey when this user has one (it uses the passkey re-auth ceremony)
    void api
      .get<PasskeyList>("/api/passkeys")
      .then((l) => setPasskeyUnlock(l.available && l.items.length ? () => passkeyReauth().then(() => true, () => false) : null))
      .catch(() => setPasskeyUnlock(null));
    const onFocus = () => void useContacts.getState().load();
    window.addEventListener("focus", onFocus);
    const t = window.setInterval(loadStatus, 10000);
    return () => {
      clearInterval(t);
      window.removeEventListener("focus", onFocus);
    };
  }, [ready, loadProfiles, loadStatus, loadFavorites]);

  // I3: intercom auto-answer, distinctive rings and caller-ID privacy, for as long as someone is signed in.
  useEffect(() => {
    if (!ready) return;
    setRingOverride(ringOverrideFor);
    const offIntercom = registerIntercom();
    const offPrivacy = registerPrivacyHeader();
    return () => {
      offIntercom();
      offPrivacy();
      setRingOverride(null);
    };
  }, [ready]);
  // Line alert modes, privacy modes and contact flags are server data: refresh when the lines change.
  const linesKey = profiles.map((p) => `${p.id}:${p.is_enabled}`).join(",");
  useEffect(() => {
    if (!ready) return;
    void refreshIntercomData();
    const onFocus = () => void refreshIntercomData();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [ready, linesKey]);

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
  const inCall = usePhone((s) => !!s.call && s.call.state !== "ended");
  const otherInCall = useTab((s) => s.otherInCall);
  useEffect(() => {
    if (!owner) {
      // Another tab took the phone: never cut a live call here, disconnect once it ends.
      if (!inCall) void phone.disconnect();
      return;
    }
    phone.sync(enabledKey ? enabledKey.split(",").map(Number) : [], activeProfileId);
  }, [owner, enabledKey, activeProfileId, inCall]);
  useEffect(() => {
    if (owner) announceCall(inCall);
  }, [owner, inCall]);
  const updateAvailable = useUpdateAvailable();
  // Read the URL on every render (not cached in state): redeeming clears the hash before the user is set, so the
  // freshly signed-in app must not remount <Provision> with the spent token.
  const provisionTokenValue = provisionToken();
  const [, bumpHash] = useState(0);
  useEffect(() => {
    const h = () => bumpHash((n) => n + 1);
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);

  useKeyboard(ready);

  // Session expired: sign out now, or after the current call (the media socket outlives the login cookie).
  const authLost = useApp((s) => s.authLost);
  const dropSession = useApp((s) => s.dropSession);
  const callDetail = useApp((s) => s.callDetail);
  const setPage = useApp((s) => s.setPage);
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
  if (provisionTokenValue) return <Provision token={provisionTokenValue} />; // F1: a sign-in link opened while signed in

  if (tab === "other") {
    return (
      <Layout>
        <div role="alert" className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
          <p className="text-lg font-semibold">DialDeck is active in another tab</p>
          <p className="max-w-sm text-sm text-muted">
            {otherInCall ? "It is on a call right now. Finish or end that call first." : "Only one tab can use the phone at a time."}
          </p>
          <button className="btn-primary" disabled={otherInCall} onClick={takeOverPhone}>
            Use here
          </button>
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <DemoBanner />
      <Suspense fallback={<div className="p-6 text-center text-muted">Loading…</div>}>
      {page === "phone" && <PhonePage />}
      {page === "recents" && <Recents />}
      {page === "contacts" && <Contacts />}
      {page === "profiles" && <Profiles />}
      {page === "settings" && <SettingsPage />}
      {page === "users" && (user.role === "admin" ? <Users /> : <PhonePage />)}
      {page === "directory" && (user.role === "admin" ? <AdminDirectory /> : <PhonePage />)}
      {page === "adminsettings" && (user.role === "admin" ? <AdminSettings /> : <PhonePage />)}
      {page === "logs" && (user.role === "admin" ? <Logs /> : <PhonePage />)}
      {page === "features" && <FeatureButtons />}
      {page === "calldetail" &&
        (callDetail ? <CallDetail number={callDetail.number} name={callDetail.name} onBack={() => setPage("recents")} /> : <Recents />)}
      {page === "status" && <StatusPage />}
      {page === "diag" && <Diagnostics />}
      {page === "account" && <Account />}
      {page === "adminboard" && (user.role === "admin" ? <AdminBoard /> : <PhonePage />)}
      </Suspense>
      <IncomingCall />
      <IntercomBanner />
      <ContactSheetHost />
      <SearchSheetHost />
      <Toaster />
      <PostCallSheet />
      <LeaveNoteHost />
      <ShortcutSheet />
      <WhatsNew />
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
