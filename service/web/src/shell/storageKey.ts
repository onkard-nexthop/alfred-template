import { agent } from "@/agent";

/** The localStorage key for one remembered shell setting, namespaced by agent. */
export function storageKey(name: string): string {
  return `${agent.id}.${name}`;
}
