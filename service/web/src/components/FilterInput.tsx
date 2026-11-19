import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { Kbd } from "@/shell/Kbd";
import { Tip } from "@/shell/Tip";

/**
 * The one filter field for list pages (ui-guidelines D8). It has a screen-reader label, a `/` hint
 * while empty, and the first Esc clears the text. The shell focuses any `[data-filter]` on `/`.
 * `noun` names the things filtered, as in "Filter tasks". `className` goes on the wrapper.
 */
export function FilterInput({
  value,
  onChange,
  noun,
  className,
}: {
  value: string;
  onChange: (v: string) => void;
  noun: string;
  className?: string;
}) {
  const label = `Filter ${noun}`;
  return (
    <div className={cn("relative w-full max-w-sm", className)}>
      <Input
        type="search"
        data-filter
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape" && value) {
            e.preventDefault();
            e.stopPropagation();
            onChange("");
          }
        }}
        className="h-8 pr-7 [&::-webkit-search-cancel-button]:hidden"
      />
      {!value && (
        <Tip label="Press / to filter" side="bottom">
          <span className="absolute inset-y-0 right-2 flex items-center coarse:hidden">
            <Kbd keys="/" />
          </span>
        </Tip>
      )}
    </div>
  );
}
