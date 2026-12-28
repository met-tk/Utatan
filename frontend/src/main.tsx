import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { StandaloneNotepadApp } from "./components/StandaloneNotepadApp";
import "./styles.css";

const isStandaloneNotepad =
  new URLSearchParams(window.location.search).get("window") === "notepad";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {isStandaloneNotepad ? <StandaloneNotepadApp /> : <App />}
  </React.StrictMode>
);
