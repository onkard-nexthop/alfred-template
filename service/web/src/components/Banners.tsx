import { Inbox } from "lucide-react";
import { Link, useLocation } from "react-router";
import { useReview } from "@/api/queries";
import { Alert, AlertDescription } from "@/components/ui/alert";

/** The notice above every page: proposals and failed edits wait on the Review page. Reads /api/review. */
export function Banners() {
  const { data } = useReview();
  const { pathname } = useLocation();
  const n = (data?.proposals?.length ?? 0) + (data?.failed?.length ?? 0);
  if (n === 0 || pathname === "/review") return null;
  return (
    <Alert className="rounded-none border-x-0 border-t-0">
      <Inbox aria-hidden="true" />
      <AlertDescription className="block">
        {n} {n === 1 ? "item needs" : "items need"} a decision on the{" "}
        <Link to="/review" className="font-medium text-brand hover:underline">
          Review
        </Link>{" "}
        page.
      </AlertDescription>
    </Alert>
  );
}
