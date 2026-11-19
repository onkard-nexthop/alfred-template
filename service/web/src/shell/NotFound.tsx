import { Link } from "react-router";
import { agent } from "@/agent";
import { Button } from "@/components/ui/button";
import { EmptyState } from "./EmptyState";

/** The page for an address no route matches. */
export function NotFound() {
  return (
    <EmptyState
      title="Page not found"
      action={
        <Button asChild variant="outline" size="sm">
          <Link to="/">Back to {agent.pages[0].label}</Link>
        </Button>
      }
    >
      This address does not match a page.
    </EmptyState>
  );
}
