import { dayLabel } from "./dayLabel";
import { Tip } from "./Tip";

/** A calendar day as words, with the ISO date in a tooltip. */
export function Day({ iso, now }: { iso: string; now?: Date }) {
  return (
    <Tip label={iso}>
      <time dateTime={iso}>{dayLabel(iso, now)}</time>
    </Tip>
  );
}
