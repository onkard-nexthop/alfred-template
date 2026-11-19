import type { ReactNode } from "react";

/**
 * The row under the top bar. The top bar carries the page title, so `title` is for a name that
 * belongs to the content, such as a pull request title. Without title, intro and actions it renders nothing.
 * Actions sit flush right at the edge of the box that holds the header. A page that caps its body
 * width puts the header and the body in that one capped box, so the header follows the body's edge.
 * Render it above `DataGuard` and `QueryError`, so an error never hides it.
 */
export function PageHeader({ title, description, actions }: { title?: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  if (!title && !description && !actions) return null;
  return (
    <div className="mb-4 flex w-full flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        {title && <h2 className="text-xl leading-7 font-[650] tracking-tight wrap-anywhere">{title}</h2>}
        {description && <div className={title ? "mt-1 text-sm text-muted-foreground" : "text-sm text-muted-foreground"}>{description}</div>}
      </div>
      {actions && <div className="ml-auto flex flex-wrap items-center justify-end gap-2">{actions}</div>}
    </div>
  );
}
