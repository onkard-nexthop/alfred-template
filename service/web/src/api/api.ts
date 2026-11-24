import { agent } from "@/agent";
import type { paths } from "./schema";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Method = "get" | "post" | "put" | "patch" | "delete";
type PathsFor<M extends Method> = { [P in keyof paths]: paths[P] extends Record<M, unknown> ? P : never }[keyof paths];
type OpOf<P extends keyof paths, M extends Method> = paths[P] extends Record<M, infer O> ? O : never;

type JsonOf<T> = T extends { content: { "application/json": infer J } } ? J : never;
type Ok<O> = O extends { responses: infer R } ? JsonOf<R[Extract<keyof R, 200 | 202>]> : never;
type Body<O> = O extends { requestBody: { content: { "application/json": infer B } } }
  ? B
  : O extends { requestBody?: { content: { "application/json": infer B } } }
    ? B
    : never;
type Params<O> = O extends { parameters: { path: infer X } } ? X : never;
type Query<O> = O extends { parameters: { query?: infer Q } } ? Q : never;

export interface Init<O> {
  /** Values for `{name}` segments in the path. */
  params?: Params<O>;
  query?: Query<O>;
  json?: Body<O>;
}

function fill(path: string, params: Record<string, string | number> | undefined, query: Record<string, unknown> | undefined): string {
  let out = path.replace(/\{(\w+)\}/g, (_, k: string) => encodeURIComponent(String(params?.[k] ?? "")));
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== null) q.set(k, String(v));
  const qs = q.toString();
  if (qs) out += `?${qs}`;
  return out;
}

/** One typed fetch. The method and path come from schema.ts. Errors carry the `error` field. */
export async function api<M extends Method, P extends PathsFor<M>>(
  method: M,
  path: P,
  init: Init<OpOf<P, M>> = {},
): Promise<Ok<OpOf<P, M>>> {
  const url = fill(path, init.params as Record<string, string | number> | undefined, init.query as Record<string, unknown> | undefined);
  const headers: Record<string, string> = {};
  let body: string | undefined;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  let res: Response;
  try {
    res = await fetch(url, { method: method.toUpperCase(), headers, body });
  } catch {
    throw new ApiError(0, `Can't reach ${agent.name}. Retry.`);
  }
  if (!res.ok) {
    let message = res.statusText;
    try {
      const j: unknown = await res.json();
      if (j && typeof j === "object" && "error" in j && typeof j.error === "string") message = j.error;
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as Ok<OpOf<P, M>>;
}

/** The raw message of any thrown value. For logs. Do not show it. */
export const errorMessage = (e: unknown): string => (e instanceof Error ? e.message : String(e));

/**
 * The words to show for a failed request. A network failure and a refused write (4xx) carry a
 * message the service wrote for the owner. Anything else is a bug, so it gets a plain line.
 */
export function friendlyError(e: unknown): string {
  if (e instanceof ApiError && (e.status === 0 || e.status === 503 || (e.status >= 400 && e.status < 500))) return e.message;
  return "Try again.";
}

/** A 503 is the service refusing a file (a newer schema). Retrying changes nothing until the agent is updated. */
export const isRefused = (e: unknown): boolean => e instanceof ApiError && e.status === 503;

/** A 404 means the thing does not exist. Retrying changes nothing. */
export const isNotFound = (e: unknown): boolean => e instanceof ApiError && e.status === 404;

/** A refetchInterval that stops while the last attempt got a 503. A manual retry starts it again. */
export const pollEvery =
  (ms: number) =>
  (query: { state: { error: unknown } }): number | false =>
    isRefused(query.state.error) ? false : ms;

/** The default query retry: once, and never after a 503. */
export const retryOnce = (count: number, e: unknown): boolean => count < 1 && !isRefused(e);
