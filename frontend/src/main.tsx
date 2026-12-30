import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { StandaloneAiApp } from "./components/StandaloneAiApp";
import { StandaloneNotepadApp } from "./components/StandaloneNotepadApp";
import "./styles.css";

const windowMode = new URLSearchParams(window.location.search).get("window");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {windowMode === "notepad" ? (
      <StandaloneNotepadApp />
    ) : windowMode === "ai" ? (
      <StandaloneAiApp />
    ) : (
      <App />
    )}
  </React.StrictMode>
);
