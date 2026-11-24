// Calls one operation of design/openapi.yaml: its route, the JWT (with a login form) or the tab's session id
// (without), and the error model {code, message, fields, abend} for every refusal.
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

  constructor(status: number, body: { code?: string; message?: string; fields?: Record<string, string>; abend?: string }) {
    super(body.message ?? `HTTP ${status}`);
    this.status = status;
    this.code = body.code ?? `http_${status}`;
    this.fields = body.fields ?? {};
    this.abend = body.abend ?? null;
  }
}

export async function request(ref: string, input: AnyInput): Promise<unknown> {
  const op = model.operations[ref];
  if (!op) throw new Error(`no operation ${ref}`);
  const path = op.path.replace(/\{([^}]+)\}/g, (_, name: string) => encodeURIComponent(input.path?.[name] ?? ''));
  const query = new URLSearchParams();
  for (const [k, v] of Object.entries(input.query ?? {})) if (v !== null && v !== undefined && v !== '') query.set(k, v);
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (model.login && !op.sign_on) {
    if (dropExpired()) throw new ApiError(401, { code: 'unauthenticated', message: 'Your session has expired: sign on again.' });
    const token = currentToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  if (op.session_header) headers['X-Session-Id'] = tabId();
  let body: string | undefined;
  if (input.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(input.body);
  }
  const qs = query.toString();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}${qs ? `?${qs}` : ''}`, { method: op.method, headers, body });
  } catch (e) {
    throw new ApiError(0, { code: 'network', message: `The server cannot be reached (${String(e)})` });
  }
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
    // an expired or refused JWT on any call but the sign-on: the one place a 401 is handled (the layout shows the
    // login form with the server's message)
    if (res.status === 401 && model.login && !op.sign_on) signOut(err.message);
    throw err;
  }
  return data;
}
