import { useId, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Kbd } from "./Kbd";

export interface ComposerProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** Runs on the submit button and on Cmd+Enter. */
  onSubmit: () => void;
  submitLabel: string;
  placeholder?: string;
  /** Classes for the field, for example a minimum height. */
  fieldClassName?: string;
  /** Disables the field and the button. */
  disabled?: boolean;
  /** True while the request runs. The button shows a spinner and stays off. */
  busy?: boolean;
  /** Extra reason to block submit. Empty text always blocks it. */
  blocked?: boolean;
  error?: string | null;
  /** Why the buttons are off. Shown as a line beside them, only while they are off. */
  whyOff?: string;
  autoFocus?: boolean;
  /** Extra buttons next to the submit button. */
  children?: ReactNode;
}

/** Every multi-line field. Cmd+Enter submits. Enter adds a newline. */
export function Composer({
  label,
  value,
  onChange,
  onSubmit,
  submitLabel,
  placeholder,
  fieldClassName,
  disabled,
  busy,
  blocked,
  error,
  whyOff,
  autoFocus,
  children,
}: ComposerProps) {
  const id = useId();
  const errId = `${id}-err`;
  const canSubmit = !disabled && !busy && !blocked && value.trim() !== "";
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} title={label} className="block min-w-0 truncate text-sm font-medium">
        {label}
      </label>
      <Textarea
        id={id}
        className={fieldClassName}
        value={value}
        disabled={disabled}
        placeholder={placeholder}
        autoFocus={autoFocus}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errId : undefined}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            if (canSubmit) onSubmit();
          }
        }}
      />
      {error && (
        <p id={errId} className="text-xs text-destructive">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={!canSubmit} onClick={onSubmit}>
          {busy && <Loader2 className="animate-spin" aria-hidden="true" />}
          {submitLabel}
        </Button>
        <Kbd keys="⌘ ↵" />
        {children}
        {whyOff && !canSubmit && !busy && <span className="text-xs text-muted-foreground">{whyOff}</span>}
      </div>
    </div>
  );
}
