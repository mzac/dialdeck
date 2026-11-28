import { Mail } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { phone } from "../phone/engine";

type Box = { profile_id: number; new: number; old: number; known: boolean; number: string };

/**
 * Envelope with a count of new voicemail messages for one account. Tap dials the account's voicemail number.
 * Renders nothing until a voicemail number is saved for the account (Accounts → edit → Voicemail number).
 * Counts come from the PBX's MWI notifications; polled every 30 s.
 */
export default function VoicemailButton({ profileId, className = "" }: { profileId: number | null; className?: string }) {
  const [box, setBox] = useState<Box | null>(null);

  useEffect(() => {
    if (profileId === null) return;
    let alive = true;
    const load = () =>
      api
        .get<Box[]>("/api/voicemail")
        .then((all) => alive && setBox(all.find((b) => b.profile_id === profileId) ?? null))
        .catch(() => {});
    void load();
    const t = window.setInterval(load, 30000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [profileId]);

  if (!box || !box.number) return null;
  return (
    <button
      className={`btn-ghost relative min-h-10 px-3 ${className}`}
      aria-label={box.new ? `Voicemail, ${box.new} new` : "Voicemail"}
      onClick={() => void phone.dialConfirm(box.number, box.profile_id)}
    >
      <Mail size={20} />
      {box.new > 0 && (
        <span className="absolute -top-1 -right-1 min-w-5 rounded-full bg-danger px-1 text-center text-xs font-semibold text-white">
          {box.new > 99 ? "99+" : box.new}
        </span>
      )}
    </button>
  );
}
