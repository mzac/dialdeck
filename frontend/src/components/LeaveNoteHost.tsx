import { useEffect, useState } from "react";
import { api } from "../api";
import { events } from "../phone/hooks";
import { usePhone } from "../phone/engine";
import { LeaveNote } from "./NotesInbox";

type DirUser = { name: string; extension: string };

const CANCELLED_MS = 3000; // hung up this quickly: the caller changed their mind, don't offer a note
const DIR_TTL_MS = 60_000;
let dirCache: { at: number; users: DirUser[] } | null = null;

async function directory(): Promise<DirUser[]> {
  if (dirCache && Date.now() - dirCache.at < DIR_TTL_MS) return dirCache.users;
  const d = await api.get<{ users?: DirUser[] }>("/api/directory");
  dirCache = { at: Date.now(), users: d.users ?? [] };
  return dirCache.users;
}

/** #103: after an unanswered outgoing call to a DialDeck user (directory-listed extension), offer to leave a note. */
export default function LeaveNoteHost() {
  const [target, setTarget] = useState<DirUser | null>(null);

  useEffect(() => {
    const first = new Map<string, number>(); // when each outgoing call first showed up
    const unsub = usePhone.subscribe((st) => {
      for (const c of st.calls) if (c.direction === "out" && !first.has(c.id)) first.set(c.id, Date.now());
    });
    const off = events.on("ended", (call, sum) => {
      const began = first.get(call.id);
      first.delete(call.id);
      if (sum.direction !== "out" || sum.durationS > 0 || !sum.number) return;
      if (began !== undefined && Date.now() - began < CANCELLED_MS) return;
      const digits = sum.number.replace(/[^0-9*#+]/g, "");
      void directory()
        .then((users) => {
          const u = users.find((x) => x.extension && x.extension === digits);
          if (u) setTarget(u);
        })
        .catch(() => {});
    });
    return () => {
      unsub();
      off();
    };
  }, []);

  if (!target) return null;
  return <LeaveNote extension={target.extension} name={target.name} onClose={() => setTarget(null)} />;
}
