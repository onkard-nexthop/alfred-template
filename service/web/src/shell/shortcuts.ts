import { agent } from "@/agent";

// Shared Retinue shortcut data. See docs/shortcuts.md in the retinue repo.
const RETINUE_AGENT: string = agent.id;
// retinue-portal:begin
function retinuePortal() {
  var host = location.hostname;
  var prefix = RETINUE_AGENT + ".";
  if (host.indexOf(prefix) !== 0) return "";
  var rest = host.slice(prefix.length);
  if (!rest) return "";
  return location.protocol + "//" + rest + (location.port ? ":" + location.port : "") + "/";
}
// retinue-portal:end

// retinue-keys:begin
var RETINUE_KEYS = [
  ["g u", "Retinue portal"],
  ["?", "Keyboard shortcuts"],
  ["⌘ K", "Command palette"],
  ["Esc", "Close or clear"],
  ["⌘ \\", "Collapse or expand the sidebar"],
  ["⌘ ↵", "Submit a multi-line field"],
  ["/", "Filter the list"],
  ["j k", "Move"],
  ["↵ o", "Open"],
];
// retinue-keys:end

/** The portal URL, or "" when the page was not opened through the portal. */
export const portalUrl = (): string => retinuePortal();

/** The "Retinue" rows of the shortcuts sheet. */
export const retinueKeys = (): [string, string][] => RETINUE_KEYS.map((r: string[]): [string, string] => [r[0], r[1]]);
