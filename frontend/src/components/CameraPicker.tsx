import { useState } from "react";
import { getCamera, setCamera, useCameras } from "../lib/videoDevices";

/**
 * Camera choice for video calls, remembered per browser (like the microphone and speaker pickers).
 * Hidden where the browser has no camera API. Labels appear once the camera permission was granted.
 */
export default function CameraPicker({ className = "" }: { className?: string }) {
  const cams = useCameras();
  const [value, setValue] = useState(getCamera());
  if (!navigator.mediaDevices?.enumerateDevices) return null;
  return (
    <label className={`block text-sm ${className}`}>
      Camera
      <select
        aria-label="Camera"
        className="input mt-1 w-full"
        value={cams.some((c) => c.deviceId === value) ? value : ""}
        disabled={cams.length === 0}
        onChange={(e) => {
          setValue(e.target.value);
          setCamera(e.target.value);
        }}
      >
        <option value="">{cams.length === 0 ? "No camera found" : "System default"}</option>
        {cams.map((c, i) => (
          <option key={c.deviceId || i} value={c.deviceId}>
            {c.label || `Camera ${i + 1}`}
          </option>
        ))}
      </select>
    </label>
  );
}
