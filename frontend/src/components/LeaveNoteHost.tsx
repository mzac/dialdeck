import { useEffect, useState } from "react";
import { api } from "../api";
import { events } from "../phone/hooks";
import { LeaveNote } from "./NotesInbox";

type DirUser = { name: string; extension: string };

/** #103: after an unanswered outgoing call to a DialDeck user (directory-listed extension), offer to leave a note. */
export default function LeaveNoteHost() {
  const [target, setTarget] = useState<DirUser | null>(null);

  useEffect(
    () =>
      events.on("ended", (_call, sum) => {
        if (sum.direction !== "out" || sum.durationS > 0 || !sum.number) return;
        const digits = sum.number.replace(/[^0-9*#+]/g, "");
        void api
          .get<{ users?: DirUser[] }>("/api/directory")
          .then((d) => {
            const u = (d.users ?? []).find((x) => x.extension && x.extension === digits);
            if (u) setTarget(u);
          })
          .catch(() => {});
      }),
    [],
  );

  if (!target) return null;
  return <LeaveNote extension={target.extension} name={target.name} onClose={() => setTarget(null)} />;
}
