import { Phone } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { useT } from "../../lib/i18n";
import { pressCall, useDialer } from "../../lib/dialer";
import { useApp } from "../../store";

type Support = { contact: string; extension: string | null };

/** The admin-set support contact. Renders nothing when none is set. A one-tap call when it has an extension. */
export default function SupportCard() {
  const t = useT();
  const setPage = useApp((s) => s.setPage);
  const [s, setS] = useState<Support | null>(null);
  useEffect(() => {
    api.get<Support>("/api/about/support").then(setS).catch(() => {});
  }, []);
  if (!s || (!s.contact && !s.extension)) return null;
  return (
    <section className="card space-y-3 p-4" aria-label={t("help.support.title")}>
      <h2 className="font-semibold">{t("help.support.title")}</h2>
      {s.contact && <p className="break-words text-sm">{s.contact}</p>}
      {s.extension && (
        <button
          className="btn-primary w-full"
          onClick={() => {
            useDialer.getState().setNumber(s.extension!);
            setPage("phone");
            pressCall();
          }}
        >
          <Phone size={16} /> {t("help.support.dial", { number: s.extension })}
        </button>
      )}
    </section>
  );
}
