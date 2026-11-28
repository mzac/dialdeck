import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";
import { registerServiceWorker } from "./lib/push";
import { unlockAudio } from "./phone/tones";
import { applyTheme, useApp } from "./store";

// iOS keeps web audio muted until the page has been touched. Unlock on any tap so the
// ringtone can play when a call comes in later.
for (const ev of ["pointerdown", "touchend", "click", "keydown"]) document.addEventListener(ev, unlockAudio, { passive: true });

void registerServiceWorker();
applyTheme(useApp.getState().theme);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme(useApp.getState().theme));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
