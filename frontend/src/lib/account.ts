// The signed-in user's own account info (GET /api/account): display name, avatar colour and picture. Cached here so the
// header menu and Settings can show the avatar without each fetching it; the Account page calls `setAccount` after a save.
import { create } from "zustand";
import { api } from "../api";

export type AccountInfo = { username: string; display_name: string; avatar_color: string; avatar_url: string };

export const useAccount = create<{ info: AccountInfo | null; rev: number; loading: boolean }>(() => ({ info: null, rev: 0, loading: false }));

/** Load once per user (re-loads when `username` differs from the cached one). Failures leave the initials fallback. */
export async function loadAccount(username?: string) {
  const s = useAccount.getState();
  if (s.loading || (s.info && (!username || s.info.username === username))) return;
  useAccount.setState({ loading: true });
  try {
    const info = await api.get<AccountInfo>("/api/account");
    useAccount.setState((x) => ({ info, loading: false, rev: x.rev + 1 }));
  } catch {
    useAccount.setState({ loading: false });
  }
}

/** The Account page saved something: replace the cache; `rev` busts the browser's cache of the picture. */
export function setAccount(info: AccountInfo) {
  useAccount.setState((s) => ({ info, rev: s.rev + 1 }));
}
