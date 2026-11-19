import { createRoot } from "react-dom/client";
import App from "./App";
import { ErrorBoundary, installGlobalErrorHandlers } from "./shell/ErrorBoundary";
import "./styles/app.css";

installGlobalErrorHandlers();

createRoot(document.getElementById("root")!).render(
  <ErrorBoundary>
    <App />
  </ErrorBoundary>,
);
