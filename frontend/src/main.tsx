import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { StandaloneAiApp } from "./components/StandaloneAiApp";
import { StandaloneNotepadApp } from "./components/StandaloneNotepadApp";
import { I18nProvider, loadInitialUiLanguage, setUiLanguage } from "./i18n";
import "./styles.css";

const initialUiLang = loadInitialUiLanguage();
setUiLanguage(initialUiLang, { broadcast: false, persistStandalone: false });

const windowMode = new URLSearchParams(window.location.search).get("window");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <I18nProvider>
      {windowMode === "notepad" ? (
        <StandaloneNotepadApp />
      ) : windowMode === "ai" ? (
        <StandaloneAiApp />
      ) : (
        <App />
      )}
    </I18nProvider>
  </React.StrictMode>
);
