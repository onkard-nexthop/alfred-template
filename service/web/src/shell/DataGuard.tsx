import { Component, type ErrorInfo, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { QueryError } from "./QueryError";
import { reportClientError, stackOf } from "./ErrorBoundary";

interface Props {
  what: string;
  onRetry: () => void;
  children: ReactNode;
}

class Guard extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    reportClientError(error.message, stackOf(error, info.componentStack));
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <QueryError
        what={this.props.what}
        onRetry={() => {
          this.setState({ failed: false });
          this.props.onRetry();
        }}
      />
    );
  }
}

/**
 * Wrap the body of a page that renders server data, under the page header and intro. The header
 * stays outside the guard, so the error state sits below it. A payload the page cannot render shows
 * the same "Can't load <what>. Retry." state as a failed request. Retry fetches the data again.
 */
export function DataGuard({ what, children }: { what: string; children: ReactNode }) {
  const qc = useQueryClient();
  return (
    <Guard what={what} onRetry={() => void qc.refetchQueries({ type: "active" })}>
      {children}
    </Guard>
  );
}
