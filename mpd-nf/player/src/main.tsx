import "@fontsource-variable/manrope";
import "@fontsource-variable/space-grotesk";
import "bootstrap/dist/css/bootstrap.min.css";
import "./style.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
