import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";

// Placeholder entry point; task 3.2 replaces it with the real App.
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <main className="p-6">Revenant graveyard</main>
  </StrictMode>,
);
