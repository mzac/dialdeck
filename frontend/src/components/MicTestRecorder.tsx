import { useEffect, useRef, useState } from "react";
import { micConstraints } from "../lib/audioDevices";
import { useT } from "../lib/i18n";

const SECONDS = 5;

/** Record 5 s from the microphone and play it back. The blob only ever lives in this page (never uploaded). */
export default function MicTestRecorder() {
  const t = useT();
  const [left, setLeft] = useState<number | null>(null);
  const [url, setUrl] = useState("");
  const [secs, setSecs] = useState(0);
  const [error, setError] = useState("");
  const urlRef = useRef("");
  const supported = typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

  useEffect(
    () => () => {
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  async function record() {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia(micConstraints());
      const rec = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      const t0 = performance.now();
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((x) => x.stop());
        if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        urlRef.current = URL.createObjectURL(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
        setUrl(urlRef.current);
        setSecs(Math.round((performance.now() - t0) / 100) / 10);
        setLeft(null);
      };
      setUrl("");
      rec.start();
      let n = SECONDS;
      setLeft(n);
      const timer = window.setInterval(() => {
        n -= 1;
        if (n <= 0) {
          clearInterval(timer);
          rec.stop();
        } else setLeft(n);
      }, 1000);
    } catch (e) {
      setError(t("diag.rec.error", { error: (e as Error).message }));
      setLeft(null);
    }
  }

  return (
    <section aria-labelledby="rec-title">
      <h2 id="rec-title" className="mb-2 text-sm font-medium text-muted">
        {t("diag.rec.title")}
      </h2>
      <div className="card space-y-3 px-4 py-3">
        <p className="text-xs text-muted">{t("diag.rec.help")}</p>
        {!supported ? (
          <p className="text-sm text-warn">{t("diag.rec.unsupported")}</p>
        ) : (
          <button className="btn-ghost w-full" disabled={left !== null} onClick={() => void record()}>
            {left !== null ? t("diag.rec.recording", { s: left }) : url ? t("diag.rec.again") : t("diag.rec.start")}
          </button>
        )}
        {url && (
          <>
            <p className="text-xs text-muted" data-testid="rec-done" data-seconds={secs}>
              {t("diag.rec.done", { s: secs })}
            </p>
            <audio controls src={url} className="w-full" aria-label={t("diag.rec.play")} data-testid="rec-audio" />
          </>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>
    </section>
  );
}
