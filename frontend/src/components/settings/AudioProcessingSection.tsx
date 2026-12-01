import { useBluetoothHint } from "../../lib/audioDevices";
import { networkSuggestsLowBandwidth, setAudioPrefs, setMusicMode, useAudioPrefs } from "../../lib/audioPrefs";
import { useT } from "../../lib/i18n";
import { AudioLines } from "lucide-react";
import { SettingsCard, Toggle } from "./ui";

/** Settings > Audio processing (this browser): echo / noise / gain, Low bandwidth, call tones, Bluetooth hint. */
export default function AudioProcessingSection() {
  const t = useT();
  const p = useAudioPrefs();
  const bt = useBluetoothHint();
  return (
    <SettingsCard title={t("incall.audioProcessing")} icon={AudioLines} help={t("incall.audioProcessingHelp")}>
      <Toggle label={t("incall.echoCancel")} checked={p.ec} onChange={(v) => setAudioPrefs({ ec: v })} />
      <Toggle label={t("incall.noiseSuppress")} checked={p.ns} onChange={(v) => setAudioPrefs({ ns: v })} />
      <Toggle label={t("incall.autoGain")} checked={p.agc} onChange={(v) => setAudioPrefs({ agc: v })} />
      <LowBandwidthToggle dark={false} />
      <Toggle label={t("incall.callTones")} help={t("incall.callTonesHelp")} checked={p.tones} onChange={(v) => setAudioPrefs({ tones: v })} />
      {bt && <p className="text-sm text-muted">{t("incall.btHint")}</p>}
    </SettingsCard>
  );
}

function LowBandwidthToggle({ dark }: { dark: boolean }) {
  const t = useT();
  const p = useAudioPrefs();
  const muted = dark ? "text-white/70" : "text-muted";
  if (!dark)
    return (
      <div>
        <Toggle label={t("incall.lowBandwidth")} help={t("incall.lowBandwidthHelp")} checked={p.lowBandwidth} onChange={(v) => setAudioPrefs({ lowBandwidth: v })} />
        {!p.lowBandwidth && networkSuggestsLowBandwidth() && (
          <p className="mt-1 text-sm text-muted">
            {t("incall.lowBandwidthSuggest")}{" "}
            <button type="button" className="underline" onClick={() => setAudioPrefs({ lowBandwidth: true })}>
              {t("incall.lowBandwidthTurnOn")}
            </button>
          </p>
        )}
      </div>
    );
  return (
    <div>
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" checked={p.lowBandwidth} onChange={(e) => setAudioPrefs({ lowBandwidth: e.target.checked })} />
        {t("incall.lowBandwidth")}
      </label>
      <p className={`mt-1 text-xs ${muted}`}>{t("incall.lowBandwidthHelp")}</p>
      {!p.lowBandwidth && networkSuggestsLowBandwidth() && (
        <p className={`mt-1 text-sm ${muted}`}>
          {t("incall.lowBandwidthSuggest")}{" "}
          <button type="button" className="underline" onClick={() => setAudioPrefs({ lowBandwidth: true })}>
            {t("incall.lowBandwidthTurnOn")}
          </button>
        </p>
      )}
    </div>
  );
}

/** The in-call extras of the Audio sheet: call volume (0-200 %), mono, balance, Music mode and Low bandwidth. */
export function CallAudioControls({ dark = false }: { dark?: boolean }) {
  const t = useT();
  const p = useAudioPrefs();
  const muted = dark ? "text-white/70" : "text-muted";
  return (
    <div className="space-y-4">
      <div>
        <div className="mb-1 flex items-center justify-between text-sm font-medium">
          <label htmlFor="audio-volume" className={muted}>
            {t("incall.callVolume")}
          </label>
          <span className={muted} dir="ltr">
            {p.volume}%
          </span>
        </div>
        <input
          id="audio-volume"
          type="range"
          min={0}
          max={200}
          step={5}
          value={p.volume}
          aria-label={t("incall.callVolume")}
          aria-valuetext={`${p.volume}%`}
          className="w-full"
          onChange={(e) => setAudioPrefs({ volume: Number(e.target.value) })}
        />
      </div>
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" checked={p.mono} onChange={(e) => setAudioPrefs({ mono: e.target.checked })} />
        {t("incall.mono")}
      </label>
      <div>
        <div className={`mb-1 flex items-center justify-between text-sm font-medium ${muted}`}>
          <label htmlFor="audio-balance">{t("incall.balance")}</label>
          <span dir="ltr">
            {t("incall.balanceLeft")} / {t("incall.balanceRight")}
          </span>
        </div>
        <input
          id="audio-balance"
          type="range"
          min={-100}
          max={100}
          step={5}
          value={Math.round(p.balance * 100)}
          aria-label={t("incall.balance")}
          className="w-full"
          onChange={(e) => setAudioPrefs({ balance: Number(e.target.value) / 100 })}
        />
      </div>
      <div>
        <label className="flex items-center gap-3 text-sm">
          <input type="checkbox" checked={p.music} onChange={(e) => setMusicMode(e.target.checked)} />
          {t("incall.musicMode")}
        </label>
        <p className={`mt-1 text-xs ${muted}`}>{t("incall.musicModeHelp")}</p>
      </div>
      <LowBandwidthToggle dark={dark} />
    </div>
  );
}
