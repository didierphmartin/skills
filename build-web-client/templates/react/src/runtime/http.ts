// Calls one operation of design/openapi.yaml: its route, the JWT (with a login form) or the tab's session id
// (without), and the error model {code, message, fields, abend} for every refusal. A 503 `maintenance` answer (the
// batch window, D6) puts the application in maintenance: the layout shows its message and a retry.
import { model } from './model';
import { currentToken, dropExpired, signOut, tabId } from './session';

export const API_URL: string = (import.meta.env.VITE_API_URL as string | undefined) ?? '/api';

// the types of a typed operation (src/api/operations.ts) from openapi-typescript's `paths`
export type Params<O> = O extends { parameters: infer P } ? P : never;
export type Body<O> = O extends { requestBody?: infer RB }
  ? RB extends { content: { 'application/json': infer B } } ? B : never
  : never;
export type Ok<O> = O extends { responses: { 200: { content: { 'application/json': infer B } } } } ? B : unknown;
export type Input<P, B> = {
  path?: P extends { path?: infer X } ? X : never;
  query?: P extends { query?: infer X } ? X : never;
  body?: B;
};
export type AnyInput = {
  path?: Record<string, string | undefined>;
  query?: Record<string, string | null | undefined>;
  body?: Record<string, unknown>;
};

/** A refusal as the server returned it (status and the error model), or a network failure (status 0). */
export class ApiError extends Error {
  status: number;
  code: string;
  fields: Record<string, string>;
  abend: string | null;

  constructor(status: number, body: { code?: string; error?: string; message?: string; fields?: Record<string, string>; abend?: string }) {
    super(body.message ?? `HTTP ${status}`);
    this.status = status;
    this.code = body.code ?? body.error ?? `http_${status}`;
    this.fields = body.fields ?? {};
    this.abend = body.abend ?? null;
  }
}

// ---------------------------------------------------------------- the batch window (D6)

let closed: string | null = null;
const watchers = new Set<(message: string | null) => void>();

/** The maintenance message while the API answers 503 `maintenance` (null: open). */
export function maintenance(): string | null {
  return closed;
}

export function onMaintenance(watcher: (message: string | null) => void): () => void {
  watchers.add(watcher);
  return () => watchers.delete(watcher);
}

/** Into maintenance (a message) or out of it (null, e.g. the user retries). */
export function setMaintenance(message: string | null): void {
  closed = message;
  watchers.forEach((w) => w(message));
}

type Call = {
  method: string;
  path: string;
  query?: Record<string, string | null | undefined>;
  body?: unknown;
  /** the sign-on: no JWT is sent, and its 401 is the form's to show */
  signOn?: boolean;
  /** the tab's session id goes with the call (no login form) */
  session?: boolean;
  /** the answer is a file (its bytes), not JSON */
  binary?: boolean;
};

/** One call to the API: the JWT or the session id, the error model for a refusal, maintenance on a 503 of the
 * batch window. */
export async function send(call: Call): Promise<unknown> {
  const query = new URLSearchParams();
  for (const [k, v] of Object.entries(call.query ?? {})) if (v !== null && v !== undefined && v !== '') query.set(k, v);
  const headers: Record<string, string> = { Accept: call.binary ? 'application/octet-stream, application/json' : 'application/json' };
  if (model.login && !call.signOn) {
    if (dropExpired()) throw new ApiError(401, { code: 'unauthenticated', message: 'Your session has expired: sign on again.' });
    const token = currentToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  if (call.session) headers['X-Session-Id'] = tabId();
  let body: string | undefined;
  if (call.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(call.body);
  }
  const qs = query.toString();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${call.path}${qs ? `?${qs}` : ''}`, { method: call.method, headers, body });
  } catch (e) {
    throw new ApiError(0, { code: 'network', message: `The server cannot be reached (${String(e)})` });
  }
  if (res.ok && call.binary) return res.blob();
  let data: unknown = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    const err = new ApiError(res.status, (data && typeof data === 'object' ? data : { message: text || res.statusText }) as object);
    // the batch window (D6): every call is answered 503 maintenance until it ends; the layout shows the message
    if (res.status === 503 && err.code === 'maintenance') setMaintenance(err.message);
    // an expired or refused JWT on any call but the sign-on: the one place a 401 is handled (the layout shows the
    // login form with the server's message)
    if (res.status === 401 && model.login && !call.signOn) signOut(err.message);
    throw err;
  }
  return data;
}

export async function request(ref: string, input: AnyInput): Promise<unknown> {
  const op = model.operations[ref];
  if (!op) throw new Error(`no operation ${ref}`);
  const path = op.path.replace(/\{([^}]+)\}/g, (_, name: string) => encodeURIComponent(input.path?.[name] ?? ''));
  return send({ method: op.method, path, query: input.query, body: input.body, signOn: op.sign_on,
    session: op.session_header });
}
