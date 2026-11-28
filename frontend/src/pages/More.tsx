import { Activity, ChevronRight, KeyRound, LogOut, Monitor, Moon, Sun, Users as UsersIcon } from "lucide-react";
import { useState } from "react";
import { useApp } from "../store";
import ChangePassword from "./ChangePassword";

export default function More() {
  const { user, theme, setTheme, setPage, logout } = useApp();
  const [pw, setPw] = useState(false);
  const [pwDone, setPwDone] = useState(false);

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4">
      <h1 className="text-xl font-semibold">More</h1>

      <section className="card divide-y divide-border">
        <div className="px-4 py-3">
          <div className="text-sm text-muted">Signed in as</div>
          <div className="font-medium">
            {user?.username} <span className="text-sm text-muted">· {user?.role}</span>
          </div>
        </div>
        <Row icon={KeyRound} label="Change password" onClick={() => setPw(!pw)} />
        {pw && (
          <div className="p-4">
            <ChangePassword
              onDone={() => {
                setPw(false);
                setPwDone(true);
              }}
            />
          </div>
        )}
        {pwDone && <p className="px-4 py-2 text-sm text-ok">Password changed.</p>}
        <Row icon={Activity} label="Connection status" onClick={() => setPage("status")} />
        {user?.role === "admin" && <Row icon={UsersIcon} label="Users" onClick={() => setPage("users")} />}
      </section>

      <section className="card p-4">
        <div className="label">Theme</div>
        <div className="grid grid-cols-3 gap-2">
          {(
            [
              ["system", "Auto", Monitor],
              ["light", "Light", Sun],
              ["dark", "Dark", Moon],
            ] as const
          ).map(([id, label, Icon]) => (
            <button key={id} onClick={() => setTheme(id)} className={`btn min-h-11 text-sm ${theme === id ? "bg-accent text-accent-fg" : "bg-surface-2"}`}>
              <Icon size={16} /> {label}
            </button>
          ))}
        </div>
      </section>

      <button className="btn-ghost w-full text-danger" onClick={() => void logout()}>
        <LogOut size={18} /> Sign out
      </button>
      <p className="text-center text-xs text-muted">
        Tip: add DialDeck to your home screen for a full-screen phone. Keep the app open to receive calls.
      </p>
    </div>
  );
}

function Row({ icon: Icon, label, onClick }: { icon: typeof KeyRound; label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex min-h-12 w-full items-center gap-3 px-4 text-left active:bg-surface-2">
      <Icon size={18} className="text-muted" />
      <span className="flex-1">{label}</span>
      <ChevronRight size={18} className="text-muted" />
    </button>
  );
}
