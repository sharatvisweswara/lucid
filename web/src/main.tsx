import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BackendRuntimeProvider } from "@/data/runtime";
import { App } from "./App";
import { applyStoredThemeOnLoad } from "@/theme/theme.runtime";
import "./index.css";

applyStoredThemeOnLoad();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BackendRuntimeProvider>
      <App />
    </BackendRuntimeProvider>
  </StrictMode>,
);
