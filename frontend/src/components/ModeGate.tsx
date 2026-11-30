import { useT } from "../lib/i18n";
import { useModeStore } from "../lib/modes";
import SecretForm from "./SecretForm";
import Sheet from "./Sheet";

/** "Enter your PIN or password" before leaving kiosk mode or opening Settings from simple mode. */
export default function ModeGate({ title, intro, onClose, onVerified }: { title: string; intro: string; onClose: () => void; onVerified: () => void }) {
  const t = useT();
  const hasPin = useModeStore((s) => s.server?.applock_set ?? false);
  return (
    <Sheet label={title} onClose={onClose} z="z-[60]">
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="text-sm text-muted">{intro}</p>
      <SecretForm hasPin={hasPin} onVerified={onVerified} />
      <button type="button" className="btn-ghost min-h-11 w-full" onClick={onClose}>
        {t("modes.applock.cancel")}
      </button>
    </Sheet>
  );
}
