import { useState } from "react";
import { getCamera, setCamera, useCameras } from "../lib/videoDevices";
import { useT } from "../lib/i18n";

/**
 * Camera choice for video calls, remembered per browser (like the microphone and speaker pickers).
 * Hidden where the browser has no camera API. Labels appear once the camera permission was granted.
 */
export default function CameraPicker({ className = "" }: { className?: string }) {
  const t = useT();
  const cams = useCameras();
  const [value, setValue] = useState(getCamera());
  if (!navigator.mediaDevices?.enumerateDevices) return null;
  return (
    <label className={`block text-sm ${className}`}>
      {t("shell.camera.label")}
      <select
        aria-label={t("shell.camera.label")}
        className="input mt-1 w-full"
        value={cams.some((c) => c.deviceId === value) ? value : ""}
        disabled={cams.length === 0}
        onChange={(e) => {
          setValue(e.target.value);
          setCamera(e.target.value);
        }}
      >
        <option value="">{cams.length === 0 ? t("shell.camera.none") : t("shell.camera.default")}</option>
        {cams.map((c, i) => (
          <option key={c.deviceId || i} value={c.deviceId}>
            {c.label || t("shell.camera.n", { n: i + 1 })}
          </option>
        ))}
      </select>
    </label>
  );
}
