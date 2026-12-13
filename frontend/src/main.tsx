import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { I18nProvider } from "./lib/I18nContext";
import "./index.css";

const root = ReactDOM.createRoot(document.getElementById("root") as HTMLElement);
const runtimeErrors: string[] = [];
window.__ytStudioErrors = runtimeErrors;
window.addEventListener("error", (event) => {
  runtimeErrors.push(event.message || String(event.error ?? "Unknown error"));
});
window.addEventListener("unhandledrejection", (event) => {
  runtimeErrors.push(String(event.reason ?? "Unhandled rejection"));
});

function waitForPywebview(timeoutMs = 2500): Promise<void> {
  if (window.pywebview) return Promise.resolve();
  return new Promise((resolve) => {
    const timer = window.setTimeout(resolve, timeoutMs);
    window.addEventListener(
      "pywebviewready",
      () => {
        window.clearTimeout(timer);
        resolve();
      },
      { once: true },
    );
  });
}

// Give PyWebView a moment to inject window.pywebview before choosing the real
// bridge; standalone `vite dev`/static audit falls back to the mock adapter.
waitForPywebview().then(() => {
  root.render(
    <React.StrictMode>
      <I18nProvider>
        <App />
      </I18nProvider>
    </React.StrictMode>,
  );
});
