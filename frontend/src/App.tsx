import { useEffect } from "react";
import IncomingCall from "./components/IncomingCall";
import Layout from "./components/Layout";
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
import { useApp } from "./store";

export default function App() {
  const { user, page, activeProfileId, loadMe, loadProfiles, loadStatus } = useApp();
  const ready = !!user && !user.must_change_password;

  useEffect(() => {
    void loadMe();
  }, [loadMe]);

  useEffect(() => {
    if (!ready) return;
    void loadProfiles();
    void loadStatus();
    const t = window.setInterval(loadStatus, 10000);
    return () => clearInterval(t);
  }, [ready, loadProfiles, loadStatus]);

  // Keep the phone registered on the active profile, whatever page is showing.
  useEffect(() => {
    if (!ready) {
      void phone.disconnect();
      return;
    }
    if (activeProfileId) void phone.connect(activeProfileId);
    else void phone.disconnect();
  }, [ready, activeProfileId]);

  // Ask before closing the tab during a call.
  const inCall = usePhone((s) => !!s.call && s.call.state !== "ended");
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
      {page === "users" && user.role === "admin" && <Users />}
      {page === "status" && <StatusPage />}
      {page === "diag" && <Diagnostics />}
      <IncomingCall />
    </Layout>
  );
}
