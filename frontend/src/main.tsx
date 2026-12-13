import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { outsideMoodle } from "./outside";
import "./styles/tokens.css";
import "./styles/sdo.css";

// до перехода страница ничего не рисует и не запрашивает; у Vite своя страница, без СДО
const away = import.meta.env.DEV ? null : outsideMoodle(location.pathname);
if (away) location.replace(away);
else
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
