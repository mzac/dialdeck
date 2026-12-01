import { useEffect } from "react";
import { loadAccount, type AccountInfo, useAccount } from "../lib/account";
import { apiUrl } from "../lib/base";
import { useT } from "../lib/i18n";
import { useApp } from "../store";

/** The user's picture, or their colour with the first letter of their name. */
export function AccountAvatar({ info, size = 64, rev = 0 }: { info: AccountInfo; size?: number; rev?: number }) {
  const t = useT();
  const name = info.display_name || info.username;
  if (info.avatar_url) {
    const url = apiUrl(info.avatar_url);
    return (
      <img
        src={rev ? `${url}${url.includes("?") ? "&" : "?"}v=${rev}` : url}
        alt={t("account.avatar.alt")}
        width={size}
        height={size}
        className="shrink-0 rounded-full object-cover"
        style={{ width: size, height: size }}
      />
    );
  }
  return (
    <div
      aria-hidden="true"
      className="flex shrink-0 items-center justify-center rounded-full bg-accent font-semibold text-accent-fg select-none"
      style={{ width: size, height: size, fontSize: size / 2.4, ...(info.avatar_color && { backgroundColor: info.avatar_color, color: "#fff" }) }}
    >
      {name.trim().charAt(0).toUpperCase() || "?"}
    </div>
  );
}

/** The signed-in user's avatar from the cached account info (initials until it loads). */
export default function UserAvatar({ size = 32 }: { size?: number }) {
  const username = useApp((s) => s.user?.username);
  const info = useAccount((s) => s.info);
  const rev = useAccount((s) => s.rev);
  useEffect(() => {
    if (username) void loadAccount(username);
  }, [username]);
  const shown = info && info.username === username ? info : { username: username ?? "", display_name: "", avatar_color: "", avatar_url: "" };
  return <AccountAvatar info={shown} size={size} rev={rev} />;
}
