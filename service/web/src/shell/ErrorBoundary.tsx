import { Component, useEffect, type ErrorInfo, type ReactNode } from "react";
import { isRouteErrorResponse, useRouteError } from "react-router";
import { agent } from "@/agent";
import { Button } from "@/components/ui/button";

/** Send one front-end error to the service log. Never throws. */
export function reportClientError(message: string, stack?: string): void {
  try {
    void fetch("/api/client-error", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, stack: stack ?? "", url: location.pathname }),
    }).catch(() => undefined);
  } catch {
    /* reporting must never break the page */
  }
}

/** The text a report carries: the error stack, then the component stack when there is one. */
export function stackOf(error: unknown, componentStack?: string | null): string {
  const base = error instanceof Error ? (error.stack ?? "") : "";
  return componentStack ? `${base}\n\nComponent stack:${componentStack}` : base;
}

/** The short line the panel shows. */
export function messageOf(error: unknown): string {
  if (isRouteErrorResponse(error)) return `${error.status} ${error.statusText}`.trim();
  return error instanceof Error ? error.message : String(error);
}

/** Report errors that no boundary sees. Call once at start-up. */
export function installGlobalErrorHandlers(): void {
  addEventListener("error", (e) => reportClientError(e.message, e.error instanceof Error ? e.error.stack : undefined));
  addEventListener("unhandledrejection", (e) => {
    const r: unknown = e.reason;
    reportClientError(r instanceof Error ? r.message : String(r), r instanceof Error ? r.stack : undefined);
  });
}

interface Props {
  children: ReactNode;
}

/** The panel both boundaries show. */
function Panel({ message, actions }: { message: string; actions: ReactNode }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-xl border border-destructive-line bg-destructive-soft p-4">
      <p className="text-sm text-destructive">Something broke on this page: {message}</p>
      <div className="flex flex-wrap gap-2">{actions}</div>
    </div>
  );
}

/**
 * The router's errorElement. React Router's own error screen never shows.
 * It reports the error once, then offers Reload and a way back to the home page.
 */
export function RouteErrorBoundary() {
  const error = useRouteError();
  useEffect(() => {
    reportClientError(messageOf(error), stackOf(error));
  }, [error]);
  return (
    <div className="p-4 md:p-6">
      <Panel
        message={messageOf(error)}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => location.reload()}>
              Reload
            </Button>
            <Button variant="outline" size="sm" onClick={() => location.assign("/")}>
              Back to {agent.pages[0].label}
            </Button>
          </>
        }
      />
    </div>
  );
}

/** Catches render errors, reports them and offers a retry. */
export class ErrorBoundary extends Component<Props, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    reportClientError(error.message, stackOf(error, info.componentStack));
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Panel
        message={this.state.error.message}
        actions={
          <Button variant="outline" size="sm" onClick={() => this.setState({ error: null })}>
            Retry
          </Button>
        }
      />
    );
  }
}
